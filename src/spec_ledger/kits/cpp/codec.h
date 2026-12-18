// The values of the C++ kit, shared by the adapter and the glue the core writes for a check. A value on the wire
// is its declared type and its text: an int and a decimal are text, a bool is "true" or "false". The decoders are
// strict: a request that sends another type, or text the type does not allow, is refused, and so is an int that
// does not fit 32 bits. Nothing is wrapped or rounded.

#pragma once

#include <cstddef>
#include <cstdint>
#include <limits>
#include <map>
#include <stdexcept>
#include <string>

// A value as the protocol sends it.
struct Tagged {
    std::string type;
    std::string text;
};

// An input the kit will not take. The adapter answers it as a crash for that case.
struct Refused : std::runtime_error {
    using std::runtime_error::runtime_error;
};

// The inputs of one request, by name.
using Inputs = std::map<std::string, Tagged>;

// One binding the glue knows about. A call with no handler cannot start, and `refusal` says why.
struct Entry {
    const char* call;                  // as the ledger writes it: `module:function`
    const char* module;                // the part before the colon
    const char* header;                // the module's file, relative to its source root; "" when there is none
    int root;                          // which source root holds the file, as an index into the settings' roots
    Tagged (*handler)(const Inputs&);  // nullptr when the call cannot start
    const char* refusal;               // the reason, when the call cannot start
    const char* inputs;                // the binding's inputs as `name:type`, sorted by name and joined by commas
    const char* outputs;               // the binding's outputs, written the same way
};

// The table the glue writes, and its size.
extern const Entry ENTRIES[];
extern const std::size_t ENTRY_COUNT;

// The input `name`, which must have the declared type `expected`.
inline const Tagged& input(const Inputs& inputs, const std::string& name, const char* expected) {
    auto found = inputs.find(name);
    if (found == inputs.end()) {
        throw Refused("no input named " + name);
    }
    if (found->second.type != expected) {
        throw Refused("input " + name + " is " + found->second.type + ", not " + expected);
    }
    return found->second;
}

// An int input: optional minus sign, digits with no leading zero, and within 32 bits.
inline int as_int(const Inputs& inputs, const std::string& name) {
    const std::string& text = input(inputs, name, "int").text;
    std::size_t start = !text.empty() && text[0] == '-' ? 1 : 0;
    bool digits = start < text.size() && text.find_first_not_of("0123456789", start) == std::string::npos;
    if (!digits || (text.size() > start + 1 && text[start] == '0')) {
        throw Refused("input " + name + " is not a whole number: " + text);
    }
    long long number = 0;
    try {
        number = std::stoll(text);
    } catch (const std::out_of_range&) {
        throw Refused("input " + name + " does not fit 32 bits: " + text);
    }
    if (number < std::numeric_limits<int>::min() || number > std::numeric_limits<int>::max()) {
        throw Refused("input " + name + " does not fit 32 bits: " + text);
    }
    return static_cast<int>(number);
}

// A bool input: true or false.
inline bool as_bool(const Inputs& inputs, const std::string& name) {
    const std::string& text = input(inputs, name, "bool").text;
    if (text != "true" && text != "false") {
        throw Refused("input " + name + " is not true or false: " + text);
    }
    return text == "true";
}

// A text input, which a str or a decimal is: the text as sent, never converted.
inline std::string as_text(const Inputs& inputs, const std::string& name) {
    auto found = inputs.find(name);
    if (found == inputs.end()) {
        throw Refused("no input named " + name);
    }
    if (found->second.type != "str" && found->second.type != "decimal") {
        throw Refused("input " + name + " is " + found->second.type + ", not str or decimal");
    }
    return found->second.text;
}

// A return value, tagged with the type the binding declares for it.
inline Tagged encoded(const char* type, int value) { return {type, std::to_string(value)}; }
inline Tagged encoded(const char* type, bool value) { return {type, value ? "true" : "false"}; }
inline Tagged encoded(const char* type, const std::string& value) { return {type, value}; }
// A string literal is text, not a bool: without this overload it would convert to bool.
inline Tagged encoded(const char* type, const char* value) { return {type, value}; }
