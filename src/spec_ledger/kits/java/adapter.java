// The JVM kits' adapter, shared by the java and kotlin kits. It runs in the check container as a single-file
// program (`java adapter.java`) with the compiled classes on its class path, and speaks the JSON-lines protocol
// the other adapters speak: the settings come from the first argument, the first line written is
// {"started": true}, then one reply per request line.
//
// Each case runs on a worker thread. A case still running at its limit gets a timeout reply and the adapter
// exits: a JVM thread cannot be stopped safely, so the rest of the batch gets no reply and is judged as an error.
// Inputs are decoded to the parameter types, and the return value is tagged with the declared output types. Both
// are strict: an unknown tag or field, or a value that does not fit its parameter, is a crash. A list is a
// java.util.List, and a record is the function's own Java record or Kotlin data class, matched by field name.

import java.io.BufferedReader;
import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.PrintStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.lang.reflect.Parameter;
import java.lang.reflect.ParameterizedType;
import java.lang.reflect.RecordComponent;
import java.lang.reflect.Type;
import java.lang.reflect.WildcardType;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.regex.Pattern;

public class Adapter {

    private static final PrintStream OUT = new PrintStream(
        new FileOutputStream(FileDescriptor.out),
        true,
        StandardCharsets.UTF_8
    );
    private static final Pattern INT = Pattern.compile("-?\\d+");
    private static final Pattern DECIMAL = Pattern.compile("-?\\d+(\\.\\d+)?");
    private static final Pattern DATE = Pattern.compile("\\d{4}-\\d{2}-\\d{2}");
    private static final Pattern DATETIME = Pattern.compile(
        "\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}(:\\d{2}(\\.\\d+)?)?(Z|[+-]\\d{2}:\\d{2})"
    );
    private static final List<String> REQUEST_FIELDS = List.of("id", "call", "inputs", "outputs");

    /** A value the wire format cannot carry, or a message that does not fit the protocol. */
    static final class WireError extends RuntimeException {

        WireError(String message) {
            super(message);
        }
    }

    /** The settings the runner passes as the first argument. */
    record Settings(List<String> roots, int caseSeconds, List<String> sourceModules) {
        static Settings read(String text) {
            Object parsed = text == null ? null : Json.parse(text);
            if (
                !(parsed instanceof Map<?, ?> map) ||
                !(map.get("roots") instanceof List<?> roots) ||
                !(map.get("case_seconds") instanceof Number seconds)
            ) {
                throw new WireError("the settings are missing roots or case_seconds");
            }
            List<String> modules =
                map.get("source_modules") instanceof List<?> items
                    ? items.stream().map(String::valueOf).toList()
                    : List.of();
            return new Settings(roots.stream().map(String::valueOf).toList(), seconds.intValue(), modules);
        }
    }

    /** One request line, checked for its shape. The inputs stay tagged until the function's parameter types are known. */
    record Request(String id, String call, Map<String, Object> inputs, Map<String, Object> outputs) {
        static Request parse(String line) {
            if (!(Json.parse(line) instanceof Map<?, ?> map)) {
                throw new WireError("the request is not an object");
            }
            for (Object key : map.keySet()) {
                if (!REQUEST_FIELDS.contains(String.valueOf(key))) {
                    throw new WireError("the request has unknown field " + key);
                }
            }
            if (
                !(map.get("id") instanceof String id) ||
                !(map.get("call") instanceof String call) ||
                !(map.get("inputs") instanceof Map<?, ?> inputs)
            ) {
                throw new WireError("the request needs a text id and call and an object of inputs");
            }
            if (!call.matches("[^:]+:[^:]+")) {
                throw new WireError("the call is not module:function: " + call);
            }
            Map<String, Object> outputs = map.get("outputs") == null ? null : object(map.get("outputs"));
            return new Request(id, call, object(inputs), outputs);
        }
    }

    public static void main(String[] args) {
        // The protocol owns stdout: a binding that prints must not corrupt the replies.
        System.setOut(new PrintStream(OutputStream.nullOutputStream(), true, StandardCharsets.UTF_8));
        try {
            run(Settings.read(args.length > 0 ? args[0] : null));
        } catch (RuntimeException error) {
            send(Map.of("outcome", "crash", "detail", describe(error)));
            System.exit(1);
        }
    }

    private static void run(Settings settings) {
        // The runner matches this line byte for byte, as it does the other adapters'.
        OUT.print("{\"started\": true}\n");
        ExecutorService worker = Executors.newSingleThreadExecutor(task -> {
            Thread thread = new Thread(task);
            thread.setDaemon(true);
            return thread;
        });
        BufferedReader lines = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        try {
            String line;
            while ((line = lines.readLine()) != null) {
                if (!line.isBlank() && !handle(line, settings, worker)) {
                    break;
                }
            }
        } catch (java.io.IOException error) {
            send(Map.of("outcome", "crash", "detail", describe(error)));
        } finally {
            worker.shutdownNow();
        }
        System.exit(0);
    }

    /** Answers one request line. Returns false when the run should end: the function could not start, or a case
     * ran past its limit. */
    private static boolean handle(String line, Settings settings, ExecutorService worker) {
        Request request;
        try {
            request = Request.parse(line);
        } catch (RuntimeException error) {
            send(Map.of("outcome", "crash", "detail", describe(error)));
            return true;
        }
        String entry = request.call().substring(0, request.call().indexOf(':'));
        Map<String, Object> reply;
        Future<Map<String, Object>> future = worker.submit(() -> answer(request));
        try {
            reply = future.get(settings.caseSeconds(), TimeUnit.SECONDS);
        } catch (TimeoutException error) {
            future.cancel(true);
            send(Map.of("id", request.id(), "modules", Map.of(), "outcome", "timeout"));
            return false;
        } catch (InterruptedException error) {
            Thread.currentThread().interrupt();
            return false;
        } catch (ExecutionException error) {
            reply = Map.of("outcome", "crash", "detail", describe(error.getCause()));
        }
        if (reply.containsKey("cannot_start")) {
            send(reply);
            return false;
        }
        Map<String, Object> sent = new LinkedHashMap<>(reply);
        sent.put("id", request.id());
        sent.put("modules", modules(entry, settings));
        send(sent);
        return true;
    }

    /** The reply for one case, run on the worker thread. Anything that cannot be started is a cannot_start reply. */
    private static Map<String, Object> answer(Request request) {
        String className = request.call().substring(0, request.call().indexOf(':'));
        String methodName = request.call().substring(request.call().indexOf(':') + 1);
        Class<?> type;
        try {
            type = Class.forName(className, true, Adapter.class.getClassLoader());
        } catch (ClassNotFoundException error) {
            return cannotStart("function not found: no module " + className);
        }
        List<Method> named = Arrays.stream(type.getDeclaredMethods())
            .filter(method -> method.getName().equals(methodName))
            .filter(
                method -> Modifier.isStatic(method.getModifiers()) && Modifier.isPublic(method.getModifiers())
            )
            .toList();
        if (named.isEmpty()) {
            return cannotStart("function not found: " + request.call());
        }
        if (named.size() > 1) {
            return cannotStart("function is overloaded, so it cannot be called by name: " + request.call());
        }
        Method method = named.get(0);
        Object[] arguments;
        try {
            arguments = bind(method, request.inputs());
        } catch (RuntimeException error) {
            return Map.of("outcome", "crash", "detail", describe(error));
        }
        Object returned;
        try {
            returned = method.invoke(null, arguments);
        } catch (InvocationTargetException error) {
            // The exception is named by its class, which the binding's errors list names.
            return Map.of("outcome", "error", "error", error.getCause().getClass().getSimpleName());
        } catch (IllegalAccessException error) {
            return Map.of("outcome", "crash", "detail", describe(error));
        }
        try {
            return Map.of("outcome", "value", "value", encodeReturn(returned, request.outputs()));
        } catch (RuntimeException error) {
            return Map.of("outcome", "unserializable", "detail", describe(error));
        }
    }

    /** The arguments in parameter order, refusing an input the function has no parameter for. */
    private static Object[] bind(Method method, Map<String, Object> inputs) {
        Parameter[] parameters = method.getParameters();
        List<String> names = Arrays.stream(parameters).map(Parameter::getName).toList();
        for (String name : inputs.keySet()) {
            if (!names.contains(name)) {
                throw new WireError("the inputs do not fit the function: no parameter " + name);
            }
        }
        Object[] values = new Object[parameters.length];
        for (int i = 0; i < parameters.length; i++) {
            String name = parameters[i].getName();
            if (!inputs.containsKey(name)) {
                throw new WireError("the inputs do not fit the function: no input for " + name);
            }
            values[i] = decode(inputs.get(name), parameters[i].getParameterizedType());
        }
        return values;
    }

    // --- values on the wire -------------------------------------------------------------------------------

    /** The Java value for a tagged input, of the parameter's type. The declared type keeps the item type of a
     * list, which the class alone does not. */
    static Object decode(Object tagged, Type declared) {
        Map<String, Object> value = tagged instanceof Map<?, ?> map ? object(map) : null;
        if (value == null || !(value.get("type") instanceof String type)) {
            throw new WireError("an input is not a tagged value");
        }
        if (type.equals("none")) {
            onlyKeys(value, type, "type");
            return null;
        }
        onlyKeys(value, type, "type", "value");
        Object text = value.get("value");
        Class<?> target = classOf(declared);
        return switch (type) {
            case "bool" -> decodeBool(text, target);
            case "int" -> decodeInt(text, target);
            case "decimal" -> decodeDecimal(text, target);
            case "float" -> decodeFloat(text, target);
            case "str" -> decodeText(text, target);
            case "date" -> decodeDate(text, target);
            case "datetime" -> decodeDateTime(text, target);
            case "list" -> decodeList(text, declared);
            case "dict" -> decodeRecord(text, target);
            default -> throw new WireError("unknown value type " + type);
        };
    }

    private static Object decodeBool(Object text, Class<?> target) {
        if (!(text instanceof Boolean flag) || !(target == boolean.class || target == Boolean.class)) {
            throw new WireError("bool value does not fit the parameter");
        }
        return flag;
    }

    private static Object decodeInt(Object text, Class<?> target) {
        if (!(text instanceof String digits) || !INT.matcher(digits).matches()) {
            throw new WireError("int value is not a whole number in text");
        }
        try {
            if (target == int.class || target == Integer.class) {
                return Integer.parseInt(digits);
            }
            if (target == long.class || target == Long.class) {
                return Long.parseLong(digits);
            }
        } catch (NumberFormatException error) {
            throw new WireError("int value is outside the range of the parameter: " + digits);
        }
        throw new WireError("int value does not fit the parameter");
    }

    private static Object decodeDecimal(Object text, Class<?> target) {
        if (
            !(text instanceof String digits) ||
            !DECIMAL.matcher(digits).matches() ||
            target != BigDecimal.class
        ) {
            throw new WireError("decimal value does not fit the parameter");
        }
        return new BigDecimal(digits);
    }

    private static Object decodeFloat(Object text, Class<?> target) {
        if (!(text instanceof String digits) || !(target == double.class || target == Double.class)) {
            throw new WireError("float value does not fit the parameter");
        }
        double number;
        try {
            number = Double.parseDouble(digits);
        } catch (NumberFormatException error) {
            throw new WireError("float value is not a number in text");
        }
        if (!Double.isFinite(number)) {
            throw new WireError("float value is not finite");
        }
        return number;
    }

    private static Object decodeText(Object text, Class<?> target) {
        if (!(text instanceof String string) || target != String.class) {
            throw new WireError("str value does not fit the parameter");
        }
        return string;
    }

    private static Object decodeDate(Object text, Class<?> target) {
        if (!(text instanceof String day) || !DATE.matcher(day).matches() || target != LocalDate.class) {
            throw new WireError("date value does not fit the parameter");
        }
        try {
            return LocalDate.parse(day);
        } catch (java.time.DateTimeException error) {
            throw new WireError("date value is not a date: " + day);
        }
    }

    private static Object decodeDateTime(Object text, Class<?> target) {
        if (
            !(text instanceof String moment) ||
            !DATETIME.matcher(moment).matches() ||
            target != OffsetDateTime.class
        ) {
            throw new WireError("datetime value does not fit the parameter");
        }
        try {
            return OffsetDateTime.parse(moment);
        } catch (java.time.DateTimeException error) {
            throw new WireError("datetime value is not a date-time with an offset: " + moment);
        }
    }

    private static Object decodeList(Object value, Type declared) {
        if (!(value instanceof List<?> items)) {
            throw new WireError("list value is not an array");
        }
        if (!(declared instanceof ParameterizedType list) || list.getRawType() != List.class) {
            throw new WireError(
                "list value does not fit the parameter: it takes a " +
                    declared.getTypeName() +
                    ", not a List with an item type"
            );
        }
        Type itemType = list.getActualTypeArguments()[0];
        if (itemType instanceof WildcardType wildcard) {
            // Kotlin compiles a List of an open type to List<? extends T>.
            itemType = wildcard.getUpperBounds()[0];
        }
        List<Object> decoded = new ArrayList<>();
        for (Object item : items) {
            decoded.add(decode(item, itemType));
        }
        return decoded;
    }

    private static Object decodeRecord(Object value, Class<?> target) {
        Map<String, Object> fields = object(value);
        RecordShape shape = SHAPES.get(target);
        if (!fields.keySet().equals(shape.readers().keySet())) {
            throw new WireError(
                "record value does not fit the parameter: " +
                    target.getSimpleName() +
                    " has the fields " +
                    shape.readers().keySet() +
                    ", not " +
                    fields.keySet()
            );
        }
        List<Object> arguments = new ArrayList<>();
        for (Map.Entry<String, Method> field : shape.readers().entrySet()) {
            arguments.add(decode(fields.get(field.getKey()), field.getValue().getGenericReturnType()));
        }
        return shape.create(arguments);
    }

    /** The class of a declared type, without its type arguments. */
    private static Class<?> classOf(Type declared) {
        if (declared instanceof Class<?> type) {
            return type;
        }
        if (declared instanceof ParameterizedType type) {
            return classOf(type.getRawType());
        }
        throw new WireError("the kit cannot pass a value of type " + declared.getTypeName());
    }

    /** Each record class's shape, read once and shared by decoding and encoding. A class that is no record
     * throws WireError on every get, because ClassValue keeps no value for it. */
    private static final ClassValue<RecordShape> SHAPES = new ClassValue<>() {
        @Override
        protected RecordShape computeValue(Class<?> type) {
            return RecordShape.of(type);
        }
    };

    /** How to build and read a Java record or a Kotlin data class: the constructor that takes every field, and
     * the method that reads each field, by field name in constructor order. */
    record RecordShape(Constructor<?> constructor, Map<String, Method> readers) {
        /** Throws WireError for any other class. */
        static RecordShape of(Class<?> type) {
            RecordShape shape = type.isRecord() ? ofJavaRecord(type) : ofDataClass(type);
            // A record may be package-private, which does not stop the project's own code from using it.
            shape.constructor().setAccessible(true);
            shape
                .readers()
                .values()
                .forEach(reader -> reader.setAccessible(true));
            return shape;
        }

        private static RecordShape ofJavaRecord(Class<?> type) {
            Map<String, Method> readers = new LinkedHashMap<>();
            for (RecordComponent component : type.getRecordComponents()) {
                readers.put(component.getName(), component.getAccessor());
            }
            try {
                return new RecordShape(type.getDeclaredConstructor(typesOf(readers.values())), readers);
            } catch (NoSuchMethodException error) {
                throw new WireError(type.getSimpleName() + " has no constructor for its fields");
            }
        }

        /** Kotlin gives a data class a component1, component2, ... method for each field, in constructor order.
         * The names come from the constructor's parameters, which the compile step keeps. */
        private static RecordShape ofDataClass(Class<?> type) {
            List<Method> components = componentsOf(type);
            Constructor<?> constructor;
            try {
                constructor = type.getConstructor(typesOf(components));
            } catch (NoSuchMethodException error) {
                throw notARecord(type);
            }
            Parameter[] parameters = constructor.getParameters();
            if (parameters.length == 0 || !parameters[0].isNamePresent()) {
                throw notARecord(type);
            }
            Map<String, Method> readers = new LinkedHashMap<>();
            for (int i = 0; i < parameters.length; i++) {
                readers.put(parameters[i].getName(), components.get(i));
            }
            return new RecordShape(constructor, readers);
        }

        private static List<Method> componentsOf(Class<?> type) {
            List<Method> components = new ArrayList<>();
            while (true) {
                try {
                    components.add(type.getMethod("component" + (components.size() + 1)));
                } catch (NoSuchMethodException error) {
                    return components;
                }
            }
        }

        private static WireError notARecord(Class<?> type) {
            return new WireError(type.getSimpleName() + " is not a Java record or a Kotlin data class");
        }

        private static Class<?>[] typesOf(Collection<Method> readers) {
            return readers.stream().map(Method::getReturnType).toArray(Class<?>[]::new);
        }

        Object create(List<Object> arguments) {
            try {
                return constructor.newInstance(arguments.toArray());
            } catch (InvocationTargetException error) {
                throw new WireError(
                    "the input could not be built: " +
                        constructor.getDeclaringClass().getSimpleName() +
                        " threw " +
                        error.getCause().getClass().getSimpleName()
                );
            } catch (ReflectiveOperationException error) {
                throw new WireError("the input could not be built: " + describe(error));
            }
        }

        /** The value of each field of `value`, by name. */
        Map<String, Object> read(Object value) {
            Map<String, Object> fields = new LinkedHashMap<>();
            for (Map.Entry<String, Method> reader : readers.entrySet()) {
                try {
                    fields.put(reader.getKey(), reader.getValue().invoke(value));
                } catch (ReflectiveOperationException error) {
                    throw new WireError("the field " + reader.getKey() + " cannot be read");
                }
            }
            return fields;
        }
    }

    /** The wire value for what the function returned: bare for one declared output, a mapping for several. With
     * no declared outputs the value is tagged by what it is at run time. */
    static Map<String, Object> encodeReturn(Object returned, Map<String, Object> outputs) {
        if (outputs == null) {
            return inferred(returned);
        }
        if (outputs.size() == 1) {
            return declared(returned, object(outputs.values().iterator().next()));
        }
        return record(returned, outputs);
    }

    /** Tags a value with the declared type it must have. */
    static Map<String, Object> declared(Object value, Map<String, Object> descriptor) {
        String type = String.valueOf(descriptor.get("type"));
        if (type.equals("optional")) {
            return value == null ? tag("none", null) : declared(value, object(descriptor.get("of")));
        }
        if (value == null) {
            throw new WireError("expected " + type + ", got nothing");
        }
        return switch (type) {
            case "str", "enum" -> tagText("str", value, descriptor.get("values"));
            case "decimal" -> tagText(
                "decimal",
                value instanceof BigDecimal number ? number.toPlainString() : value
            );
            case "date" -> tagText("date", value instanceof LocalDate day ? day.toString() : value);
            case "datetime" -> tagText(
                "datetime",
                value instanceof OffsetDateTime moment
                    ? moment.format(DateTimeFormatter.ISO_OFFSET_DATE_TIME)
                    : value
            );
            case "bool" -> {
                if (!(value instanceof Boolean flag)) {
                    throw new WireError("expected a boolean");
                }
                yield tag("bool", flag);
            }
            case "int" -> {
                if (!(value instanceof Integer || value instanceof Long)) {
                    throw new WireError("expected a whole number");
                }
                yield tag("int", String.valueOf(value));
            }
            case "float" -> {
                if (!(value instanceof Double number) || !Double.isFinite(number)) {
                    throw new WireError("expected a finite decimal number");
                }
                yield tag("float", String.valueOf(number));
            }
            case "list" -> {
                if (!(value instanceof List<?> items)) {
                    throw new WireError("expected a list");
                }
                List<Object> encoded = new ArrayList<>();
                for (Object item : items) {
                    encoded.add(declared(item, object(descriptor.get("items"))));
                }
                yield tag("list", encoded);
            }
            case "record" -> record(value, object(descriptor.get("fields")));
            default -> throw new WireError("unknown declared type " + type);
        };
    }

    /** Tags a value with a text type, after checking it is text. The core judges a decimal or a date. */
    private static Map<String, Object> tagText(String type, Object value) {
        return tagText(type, value, null);
    }

    private static Map<String, Object> tagText(String type, Object value, Object allowed) {
        if (!(value instanceof String text)) {
            throw new WireError("expected text for " + type);
        }
        if (allowed != null && !(allowed instanceof List<?> list && list.contains(text))) {
            throw new WireError(text + " is not one of the allowed values");
        }
        return tag(type, text);
    }

    private static Map<String, Object> record(Object value, Map<String, Object> fields) {
        Map<?, ?> map = value instanceof Map<?, ?> given ? given : SHAPES.get(value.getClass()).read(value);
        Map<String, Object> encoded = new LinkedHashMap<>();
        for (String name : fields.keySet()) {
            if (!map.containsKey(name)) {
                throw new WireError("expected the fields " + fields.keySet());
            }
            encoded.put(name, declared(map.get(name), object(fields.get(name))));
        }
        if (map.size() != fields.size()) {
            throw new WireError("expected the fields " + fields.keySet());
        }
        return tag("dict", encoded);
    }

    /** Tags a value by its Java type, for a binding that declares no output types. */
    static Map<String, Object> inferred(Object value) {
        if (value == null) {
            return tag("none", null);
        }
        if (value instanceof Boolean flag) {
            return tag("bool", flag);
        }
        if (value instanceof String text) {
            return tag("str", text);
        }
        if (value instanceof Integer || value instanceof Long) {
            return tag("int", String.valueOf(value));
        }
        if (value instanceof Double number && Double.isFinite(number)) {
            return tag("float", String.valueOf(number));
        }
        if (value instanceof List<?> items) {
            List<Object> encoded = new ArrayList<>();
            for (Object item : items) {
                encoded.add(inferred(item));
            }
            return tag("list", encoded);
        }
        if (value instanceof Map<?, ?> map) {
            Map<String, Object> encoded = new LinkedHashMap<>();
            for (Map.Entry<?, ?> entry : map.entrySet()) {
                encoded.put(String.valueOf(entry.getKey()), inferred(entry.getValue()));
            }
            return tag("dict", encoded);
        }
        throw new WireError("a " + value.getClass().getSimpleName() + " cannot be sent");
    }

    private static Map<String, Object> tag(String type, Object value) {
        Map<String, Object> tagged = new LinkedHashMap<>();
        tagged.put("type", type);
        if (!type.equals("none")) {
            tagged.put("value", value);
        }
        return tagged;
    }

    // --- modules ------------------------------------------------------------------------------------------

    /** The file each loaded class came from, for the classes under a source root's top-level modules. */
    private static Map<String, Object> modules(String className, Settings settings) {
        Map<String, Object> found = new LinkedHashMap<>();
        if (!settings.sourceModules().contains(className.split("\\.")[0])) {
            return found;
        }
        int dot = className.lastIndexOf('.');
        String simple = className.substring(dot + 1);
        String directory = dot < 0 ? "" : className.substring(0, dot).replace('.', '/') + "/";
        List<String> names = new ArrayList<>(List.of(simple + ".java", simple + ".kt"));
        if (simple.endsWith("Kt") && simple.length() > 2) {
            names.add(simple.substring(0, simple.length() - 2) + ".kt");
        }
        for (String root : settings.roots()) {
            for (String name : names) {
                Path file = Path.of(root, directory + name);
                if (Files.isRegularFile(file)) {
                    found.put(className, file.toString());
                    return found;
                }
            }
        }
        return found;
    }

    // --- helpers ------------------------------------------------------------------------------------------

    private static void onlyKeys(Map<String, Object> value, String type, String... allowed) {
        for (String key : value.keySet()) {
            if (!Arrays.asList(allowed).contains(key)) {
                throw new WireError(type + " value has unknown field " + key);
            }
        }
    }

    /** A JSON object as a map, or a wire error when it is not one. */
    @SuppressWarnings("unchecked")
    private static Map<String, Object> object(Object value) {
        if (!(value instanceof Map<?, ?> map)) {
            throw new WireError("expected an object");
        }
        for (Object key : map.keySet()) {
            if (!(key instanceof String)) {
                throw new WireError("expected text keys");
            }
        }
        return (Map<String, Object>) map;
    }

    private static Map<String, Object> cannotStart(String message) {
        return Map.of("cannot_start", message);
    }

    private static String describe(Throwable error) {
        return error.getMessage() == null ? error.getClass().getSimpleName() : error.getMessage();
    }

    private static void send(Map<String, Object> message) {
        OUT.print(Json.write(message) + "\n");
    }

    /** A strict JSON reader and writer: the JDK has none, and the protocol needs no more than this. */
    static final class Json {

        private final String text;
        private int at;

        private Json(String text) {
            this.text = text;
        }

        static Object parse(String text) {
            Json json = new Json(text);
            Object value = json.value();
            json.skipSpace();
            if (json.at != text.length()) {
                throw new WireError("the JSON has text after its value");
            }
            return value;
        }

        static String write(Object value) {
            StringBuilder out = new StringBuilder();
            writeTo(out, value);
            return out.toString();
        }

        private static void writeTo(StringBuilder out, Object value) {
            if (value == null) {
                out.append("null");
            } else if (value instanceof String text) {
                quote(out, text);
            } else if (value instanceof Map<?, ?> map) {
                out.append('{');
                boolean first = true;
                for (Map.Entry<?, ?> entry : map.entrySet()) {
                    if (!first) {
                        out.append(", ");
                    }
                    first = false;
                    quote(out, String.valueOf(entry.getKey()));
                    out.append(": ");
                    writeTo(out, entry.getValue());
                }
                out.append('}');
            } else if (value instanceof List<?> items) {
                out.append('[');
                for (int i = 0; i < items.size(); i++) {
                    if (i > 0) {
                        out.append(", ");
                    }
                    writeTo(out, items.get(i));
                }
                out.append(']');
            } else {
                out.append(value);
            }
        }

        private static void quote(StringBuilder out, String text) {
            out.append('"');
            for (char c : text.toCharArray()) {
                switch (c) {
                    case '"' -> out.append("\\\"");
                    case '\\' -> out.append("\\\\");
                    case '\n' -> out.append("\\n");
                    case '\r' -> out.append("\\r");
                    case '\t' -> out.append("\\t");
                    default -> {
                        if (c < 0x20) {
                            out.append(String.format("\\u%04x", (int) c));
                        } else {
                            out.append(c);
                        }
                    }
                }
            }
            out.append('"');
        }

        private void skipSpace() {
            while (at < text.length() && " \t\n\r".indexOf(text.charAt(at)) >= 0) {
                at++;
            }
        }

        private Object value() {
            skipSpace();
            if (at >= text.length()) {
                throw new WireError("the JSON ends early");
            }
            char c = text.charAt(at);
            return switch (c) {
                case '{' -> object();
                case '[' -> array();
                case '"' -> string();
                case 't' -> literal("true", Boolean.TRUE);
                case 'f' -> literal("false", Boolean.FALSE);
                case 'n' -> literal("null", null);
                default -> number();
            };
        }

        private Map<String, Object> object() {
            Map<String, Object> map = new LinkedHashMap<>();
            at++;
            skipSpace();
            if (take('}')) {
                return map;
            }
            do {
                skipSpace();
                if (!peek('"')) {
                    throw new WireError("a JSON key is not text");
                }
                String key = string();
                skipSpace();
                expect(':');
                map.put(key, value());
                skipSpace();
            } while (take(','));
            expect('}');
            return map;
        }

        private List<Object> array() {
            List<Object> items = new ArrayList<>();
            at++;
            skipSpace();
            if (take(']')) {
                return items;
            }
            do {
                items.add(value());
                skipSpace();
            } while (take(','));
            expect(']');
            return items;
        }

        private String string() {
            at++;
            StringBuilder out = new StringBuilder();
            while (at < text.length()) {
                char c = text.charAt(at++);
                if (c == '"') {
                    return out.toString();
                }
                if (c < 0x20) {
                    throw new WireError("a JSON string has a control character");
                }
                if (c != '\\') {
                    out.append(c);
                    continue;
                }
                if (at >= text.length()) {
                    break;
                }
                char escape = text.charAt(at++);
                switch (escape) {
                    case '"', '\\', '/' -> out.append(escape);
                    case 'b' -> out.append('\b');
                    case 'f' -> out.append('\f');
                    case 'n' -> out.append('\n');
                    case 'r' -> out.append('\r');
                    case 't' -> out.append('\t');
                    case 'u' -> {
                        if (at + 4 > text.length()) {
                            throw new WireError("a JSON escape is cut short");
                        }
                        out.append((char) Integer.parseInt(text.substring(at, at + 4), 16));
                        at += 4;
                    }
                    default -> throw new WireError("a JSON escape is not known");
                }
            }
            throw new WireError("a JSON string is not closed");
        }

        private Object literal(String word, Object value) {
            if (!text.startsWith(word, at)) {
                throw new WireError("the JSON is not valid");
            }
            at += word.length();
            return value;
        }

        private Object number() {
            Pattern number = Pattern.compile("-?(0|[1-9]\\d*)(\\.\\d+)?([eE][+-]?\\d+)?");
            var matcher = number.matcher(text).region(at, text.length());
            if (!matcher.lookingAt()) {
                throw new WireError("the JSON is not valid");
            }
            String digits = matcher.group();
            at += digits.length();
            if (digits.contains(".") || digits.contains("e") || digits.contains("E")) {
                return Double.parseDouble(digits);
            }
            return Long.parseLong(digits);
        }

        private boolean peek(char c) {
            return at < text.length() && text.charAt(at) == c;
        }

        private boolean take(char c) {
            if (peek(c)) {
                at++;
                return true;
            }
            return false;
        }

        private void expect(char c) {
            if (!take(c)) {
                throw new WireError("the JSON expected '" + c + "'");
            }
        }
    }
}
