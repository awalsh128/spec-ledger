// Runs one case of the Go kit. The compile step links this with the project's packages and with glue.go, which the
// core writes for the check's bindings: `entries` is its table. The adapter starts this program with the settings
// as its argument and one request on stdin, and reads two lines from file descriptor 3: the module of the call and
// the file it is in, then the reply.
//
// This file is compiled in the project's module, so it keeps to the language of old go.mod files: no generics, no
// `any`.
package main

import (
	"encoding"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"math/big"
	"os"
	"reflect"
	"regexp"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"
)

// entry is one binding. It has either a function to call or the reason it cannot be called. Two clauses can bind
// one function with different inputs, so a request finds its entry by the call and the names of its inputs.
type entry struct {
	call       string
	module     string
	root       int    // the index of the source root the module is in
	file       string // the file that defines the function, under that root
	function   interface{}
	parameters []string // in the function's order; the binding's inputs when it cannot be called
	errors     []listedError
	refusal    string
}

// listedError is an error the binding lists: a variable of the package, or the name of an error type when the
// variable is nil.
type listedError struct {
	name     string
	variable interface{}
}

type request struct {
	ID      string                `json:"id"`
	Call    string                `json:"call"`
	Inputs  map[string]tagged     `json:"inputs"`
	Outputs map[string]descriptor `json:"outputs"`
}

// tagged is an input on the wire.
type tagged struct {
	Type  string          `json:"type"`
	Value json.RawMessage `json:"value"`
}

// returned is an output on the wire.
type returned struct {
	Type  string      `json:"type"`
	Value interface{} `json:"value,omitempty"`
}

// descriptor is an output's declared type, with the parts it is made of.
type descriptor struct {
	Type   string                `json:"type"`
	Items  *descriptor           `json:"items"`
	Of     *descriptor           `json:"of"`
	Fields map[string]descriptor `json:"fields"`
}

type reply struct {
	ID      string            `json:"id"`
	Modules map[string]string `json:"modules"`
	Outcome string            `json:"outcome"`
	Value   *returned         `json:"value,omitempty"`
	Error   string            `json:"error,omitempty"`
	Detail  string            `json:"detail,omitempty"`
}

var (
	errorType       = reflect.TypeOf((*error)(nil)).Elem()
	unmarshalerType = reflect.TypeOf((*encoding.TextUnmarshaler)(nil)).Elem()
	ratType         = reflect.TypeOf(big.Rat{})
	bigFloatType    = reflect.TypeOf(big.Float{})
	timeType        = reflect.TypeOf(time.Time{})

	decimalText = regexp.MustCompile(`^-?[0-9]+(\.[0-9]+)?$`)
)

const dateLayout = "2006-01-02"

func main() {
	out := os.NewFile(3, "replies")
	var settings struct {
		Roots []string `json:"roots"`
	}
	check(json.Unmarshal([]byte(os.Args[1]), &settings))
	line, err := io.ReadAll(os.Stdin)
	check(err)
	var asked request
	check(json.Unmarshal(line, &asked))

	found := find(asked)
	modules := map[string]string{}
	if found.refusal == "" {
		modules[found.module] = settings.Roots[found.root] + "/" + found.file
	}
	send(out, modules)
	if found.refusal != "" {
		send(out, map[string]string{"cannot_start": found.refusal})
		return
	}
	answered := answer(found, asked)
	answered.ID, answered.Modules = asked.ID, modules
	send(out, answered)
}

func check(err error) {
	if err != nil {
		panic(err)
	}
}

func send(out io.Writer, message interface{}) {
	line, err := json.Marshal(message)
	check(err)
	_, err = out.Write(append(line, '\n'))
	check(err)
}

func find(asked request) entry {
	for _, each := range entries {
		if each.call == asked.Call && hasInputs(asked, each.parameters) {
			return each
		}
	}
	return entry{refusal: "no binding of this kit has that call and those inputs: " + asked.Call}
}

func hasInputs(asked request, names []string) bool {
	for _, name := range names {
		if _, ok := asked.Inputs[name]; !ok {
			return false
		}
	}
	return len(names) == len(asked.Inputs)
}

// answer calls the function and encodes what it gave back. A panic in the call is a crash, never a named error.
func answer(found entry, asked request) (answered reply) {
	function := reflect.ValueOf(found.function)
	if problem := unsupported(function.Type(), found); problem != "" {
		return reply{Outcome: "crash", Detail: problem}
	}
	arguments := make([]reflect.Value, len(found.parameters))
	for i, name := range found.parameters {
		argument, err := decode(asked.Inputs[name], function.Type().In(i))
		if err != nil {
			return reply{Outcome: "crash", Detail: "input " + name + " refused: " + err.Error()}
		}
		arguments[i] = argument
	}

	defer func() {
		if reason := recover(); reason != nil {
			answered = reply{Outcome: "crash", Detail: fmt.Sprintf("panic: %v", reason)}
		}
	}()
	var results []reflect.Value
	if function.Type().IsVariadic() {
		results = function.CallSlice(arguments)
	} else {
		results = function.Call(arguments)
	}
	last := results[len(results)-1]
	if last.Type() == errorType && !last.IsNil() {
		return reply{Outcome: "error", Error: errorName(last.Interface().(error), found.errors)}
	}
	value, err := encodeOutputs(results[0], asked.Outputs)
	if err != nil {
		return reply{Outcome: "unserializable", Detail: err.Error()}
	}
	return reply{Outcome: "value", Value: &value}
}

// unsupported says why a function's shape cannot be bound, or "".
func unsupported(function reflect.Type, found entry) string {
	if function.NumIn() != len(found.parameters) {
		return "the function has a parameter with no name"
	}
	values := function.NumOut()
	if values > 0 && function.Out(values-1) == errorType {
		values--
	}
	if values != 1 {
		return fmt.Sprintf("the function returns %d values besides an error; the Go kit takes one, so return several as a struct", values)
	}
	return ""
}

// errorName is the first listed error that err is or wraps. An error the binding does not list is given with its
// message, in a form no listed name can have.
func errorName(err error, listed []listedError) string {
	for _, each := range listed {
		if variable, ok := each.variable.(error); ok {
			if errors.Is(err, variable) {
				return each.name
			}
			continue
		}
		for wrapped := err; wrapped != nil; wrapped = errors.Unwrap(wrapped) {
			named := reflect.TypeOf(wrapped)
			if named.Kind() == reflect.Ptr {
				named = named.Elem()
			}
			if named.Name() == each.name {
				return each.name
			}
		}
	}
	return fmt.Sprintf("%T (%s)", err, err)
}

// --- inputs -------------------------------------------------------------------------------------------------

// decode gives the input as a value of the parameter's type. It never changes a value to make it fit.
func decode(input tagged, want reflect.Type) (reflect.Value, error) {
	if want.Kind() == reflect.Ptr {
		if input.Type == "none" {
			return reflect.Zero(want), nil
		}
		value, err := decode(input, want.Elem())
		if err != nil {
			return value, err
		}
		pointer := reflect.New(want.Elem())
		pointer.Elem().Set(value)
		return pointer, nil
	}
	into := reflect.New(want).Elem()
	switch input.Type {
	case "none":
		return into, fmt.Errorf("no value needs a pointer, not %s", want)
	case "bool":
		return into, decodeBool(input, into)
	case "list":
		return into, decodeList(input, into)
	case "dict":
		return into, decodeRecord(input, into)
	}
	var text string
	if err := json.Unmarshal(input.Value, &text); err != nil {
		return into, fmt.Errorf("%s value is not text", input.Type)
	}
	return into, decodeText(input.Type, text, into)
}

func decodeBool(input tagged, into reflect.Value) error {
	if into.Kind() != reflect.Bool {
		return mismatch("bool", into.Type())
	}
	var value bool
	if err := json.Unmarshal(input.Value, &value); err != nil {
		return errors.New("bool value is not true or false")
	}
	into.SetBool(value)
	return nil
}

func decodeList(input tagged, into reflect.Value) error {
	if into.Kind() != reflect.Slice {
		return mismatch("list", into.Type())
	}
	var items []tagged
	if err := json.Unmarshal(input.Value, &items); err != nil {
		return errors.New("list value is not a list")
	}
	into.Set(reflect.MakeSlice(into.Type(), len(items), len(items)))
	for i, item := range items {
		value, err := decode(item, into.Type().Elem())
		if err != nil {
			return fmt.Errorf("item %d: %w", i+1, err)
		}
		into.Index(i).Set(value)
	}
	return nil
}

func decodeRecord(input tagged, into reflect.Value) error {
	var parts map[string]tagged
	if err := json.Unmarshal(input.Value, &parts); err != nil {
		return errors.New("record value is not an object")
	}
	names := make([]string, 0, len(parts))
	for name := range parts {
		names = append(names, name)
	}
	fields, err := recordFields(into.Type(), names)
	if err != nil {
		return err
	}
	for name, part := range parts {
		value, err := decode(part, into.Field(fields[name]).Type())
		if err != nil {
			return fmt.Errorf("field %s: %w", name, err)
		}
		into.Field(fields[name]).Set(value)
	}
	return nil
}

// decodeText sets a value the wire carries as text.
func decodeText(declared, text string, into reflect.Value) error {
	want := into.Type()
	switch declared {
	case "str":
		if want.Kind() != reflect.String {
			return mismatch("str or enum", want)
		}
		into.SetString(text)
		return nil
	case "int":
		return decodeInt(text, into)
	case "float":
		if want.Kind() != reflect.Float64 {
			return mismatch("float", want)
		}
		value, err := strconv.ParseFloat(text, 64)
		into.SetFloat(value)
		return err
	case "decimal":
		return decodeDecimal(text, into)
	case "date", "datetime":
		if want != timeType {
			return mismatch(declared, want)
		}
		layout := time.RFC3339Nano
		if declared == "date" {
			layout = dateLayout
		}
		value, err := time.Parse(layout, text)
		into.Set(reflect.ValueOf(value))
		return err
	}
	return fmt.Errorf("unknown value type %s", declared)
}

func decodeInt(text string, into reflect.Value) error {
	want := into.Type()
	switch {
	case isSigned(want.Kind()):
		value, err := strconv.ParseInt(text, 10, want.Bits())
		if err != nil {
			return fmt.Errorf("%s does not fit %s", text, want)
		}
		into.SetInt(value)
	case isUnsigned(want.Kind()):
		value, err := strconv.ParseUint(text, 10, want.Bits())
		if err != nil {
			return fmt.Errorf("%s does not fit %s", text, want)
		}
		into.SetUint(value)
	default:
		return mismatch("int", want)
	}
	return nil
}

func decodeDecimal(text string, into reflect.Value) error {
	if into.Type() == ratType {
		if _, ok := into.Addr().Interface().(*big.Rat).SetString(text); !ok {
			return fmt.Errorf("not a decimal: %s", text)
		}
		return nil
	}
	if !isDecimalText(into.Type()) {
		return mismatch("decimal", into.Type())
	}
	return into.Addr().Interface().(encoding.TextUnmarshaler).UnmarshalText([]byte(text))
}

// --- outputs ------------------------------------------------------------------------------------------------

// encodeOutputs tags what the function returned: the value itself for one declared output, a struct for several.
func encodeOutputs(value reflect.Value, outputs map[string]descriptor) (returned, error) {
	if len(outputs) == 1 {
		for _, declared := range outputs {
			return encode(value, declared)
		}
	}
	return encode(value, descriptor{Type: "record", Fields: outputs})
}

func encode(value reflect.Value, declared descriptor) (returned, error) {
	if declared.Type == "optional" {
		if value.Kind() != reflect.Ptr {
			return returned{}, mismatch("optional", value.Type())
		}
		if value.IsNil() {
			return returned{Type: "none"}, nil
		}
		return encode(value.Elem(), *declared.Of)
	}
	if value.Kind() == reflect.Ptr {
		if value.IsNil() {
			return returned{}, fmt.Errorf("nil where the binding declares %s", declared.Type)
		}
		value = value.Elem()
	}
	switch declared.Type {
	case "bool":
		if value.Kind() != reflect.Bool {
			return returned{}, mismatch("bool", value.Type())
		}
		return returned{"bool", value.Bool()}, nil
	case "list":
		return encodeList(value, declared)
	case "record":
		return encodeRecord(value, declared)
	}
	text, err := encodeText(value, declared.Type)
	if declared.Type == "enum" {
		return returned{"str", text}, err
	}
	return returned{declared.Type, text}, err
}

func encodeList(value reflect.Value, declared descriptor) (returned, error) {
	if value.Kind() != reflect.Slice {
		return returned{}, mismatch("list", value.Type())
	}
	items := make([]returned, value.Len()) // a nil slice is an empty list
	for i := range items {
		item, err := encode(value.Index(i), *declared.Items)
		if err != nil {
			return returned{}, fmt.Errorf("item %d: %w", i+1, err)
		}
		items[i] = item
	}
	return returned{"list", items}, nil
}

func encodeRecord(value reflect.Value, declared descriptor) (returned, error) {
	names := make([]string, 0, len(declared.Fields))
	for name := range declared.Fields {
		names = append(names, name)
	}
	fields, err := recordFields(value.Type(), names)
	if err != nil {
		return returned{}, err
	}
	parts := map[string]returned{}
	for name, part := range declared.Fields {
		encoded, err := encode(value.Field(fields[name]), part)
		if err != nil {
			return returned{}, fmt.Errorf("field %s: %w", name, err)
		}
		parts[name] = encoded
	}
	return returned{"dict", parts}, nil
}

// encodeText gives the text of a value the wire carries as text.
func encodeText(value reflect.Value, declared string) (string, error) {
	kind := value.Kind()
	switch {
	case (declared == "str" || declared == "enum") && kind == reflect.String:
		if !utf8.ValidString(value.String()) {
			return "", errors.New("the text is not valid UTF-8")
		}
		return value.String(), nil
	case declared == "int" && isSigned(kind):
		return strconv.FormatInt(value.Int(), 10), nil
	case declared == "int" && isUnsigned(kind):
		return strconv.FormatUint(value.Uint(), 10), nil
	case declared == "float" && kind == reflect.Float64:
		if math.IsNaN(value.Float()) || math.IsInf(value.Float(), 0) {
			return "", fmt.Errorf("not a finite number: %v", value.Float())
		}
		return strconv.FormatFloat(value.Float(), 'g', -1, 64), nil
	case declared == "decimal":
		return encodeDecimal(value)
	case declared == "date" && value.Type() == timeType:
		return encodeDate(value.Interface().(time.Time))
	case declared == "datetime" && value.Type() == timeType:
		return encodeDatetime(value.Interface().(time.Time))
	}
	return "", mismatch(declared, value.Type())
}

func encodeDecimal(value reflect.Value) (string, error) {
	// The methods may need a pointer, and a returned value has no address of its own.
	pointer := reflect.New(value.Type())
	pointer.Elem().Set(value)
	if rat, ok := pointer.Interface().(*big.Rat); ok {
		places, exact := rat.FloatPrec()
		if !exact {
			return "", fmt.Errorf("%s has no exact decimal", rat)
		}
		return rat.FloatString(places), nil
	}
	marshaler, ok := pointer.Interface().(encoding.TextMarshaler)
	if !ok || !isDecimalText(value.Type()) {
		return "", mismatch("decimal", value.Type())
	}
	text, err := marshaler.MarshalText()
	if err != nil {
		return "", err
	}
	if !decimalText.Match(text) {
		return "", fmt.Errorf("not a decimal: %s", text)
	}
	return string(text), nil
}

func encodeDate(value time.Time) (string, error) {
	hour, minute, second := value.Clock()
	if hour != 0 || minute != 0 || second != 0 || value.Nanosecond() != 0 {
		return "", fmt.Errorf("%s has a time of day, and the binding declares a date", value.Format(time.RFC3339Nano))
	}
	return value.Format(dateLayout), nil
}

func encodeDatetime(value time.Time) (string, error) {
	// The core keeps microseconds, and the format keeps whole minutes of offset. Both would cut off the rest.
	if value.Nanosecond()%1000 != 0 {
		return "", fmt.Errorf("%s is finer than a microsecond", value.Format(time.RFC3339Nano))
	}
	if _, offset := value.Zone(); offset%60 != 0 {
		return "", errors.New("the offset is not a whole number of minutes")
	}
	return value.Format(time.RFC3339Nano), nil
}

// --- types --------------------------------------------------------------------------------------------------

func mismatch(declared string, got reflect.Type) error {
	if got.Kind() == reflect.Map {
		return fmt.Errorf("the binding declares %s, and the Go kit does not take a map (%s)", declared, got)
	}
	return fmt.Errorf("the binding declares %s, and the Go type is %s", declared, got)
}

func isSigned(kind reflect.Kind) bool { return kind >= reflect.Int && kind <= reflect.Int64 }

func isUnsigned(kind reflect.Kind) bool { return kind >= reflect.Uint && kind <= reflect.Uint64 }

// isDecimalText says whether a type can carry a decimal as its own text. big.Float can read one, but it rounds,
// and time.Time is never a number.
func isDecimalText(kind reflect.Type) bool {
	return kind != bigFloatType && kind != timeType && reflect.PtrTo(kind).Implements(unmarshalerType)
}

// recordFields gives the index of each named field of a struct. A field's name is its json tag's, or else its own.
// The struct must have exactly these fields, so that none is left unset or unread without a word.
func recordFields(record reflect.Type, names []string) (map[string]int, error) {
	if record.Kind() != reflect.Struct {
		return nil, mismatch("record", record)
	}
	fields := map[string]int{}
	for i := 0; i < record.NumField(); i++ {
		field := record.Field(i)
		name := strings.Split(field.Tag.Get("json"), ",")[0]
		if field.PkgPath != "" || field.Anonymous || name == "-" {
			return nil, fmt.Errorf("%s has a field the Go kit cannot use: %s is unexported, embedded or left out of JSON", record, field.Name)
		}
		if name == "" {
			name = field.Name
		}
		fields[name] = i
	}
	if len(fields) != record.NumField() || len(fields) != len(names) {
		return nil, fmt.Errorf("the fields of %s are not the binding's (%s)", record, strings.Join(names, ", "))
	}
	for _, name := range names {
		if _, ok := fields[name]; !ok {
			return nil, fmt.Errorf("%s has no field %s", record, name)
		}
	}
	return fields, nil
}
