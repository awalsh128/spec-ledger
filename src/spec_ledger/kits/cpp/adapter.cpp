// The C++ kit's adapter. The core writes the glue for a check's bindings and the compile step links it, with
// the project's sources, into this program. It reads one JSON request per line on stdin and writes one reply
// per line, after a start line. Each case runs in a child process: a crash in the project's code is a crash
// reply for that case, and a case past its time limit is killed and answered as a timeout. The other cases
// still run.
//
// Settings arrive as the one argument: {"roots": [...], "case_seconds": N, ...}, where each root is the
// source root's path in the run container.

#include <cxxabi.h>
#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>

#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <memory>
#include <string>
#include <typeinfo>
#include <utility>
#include <vector>

#include "codec.h"

namespace {

// A JSON value. Numbers keep their text, which is all the protocol uses them for.
struct Json {
    enum Kind { Null, Bool, Number, String, Array, Object };
    Kind kind = Null;
    bool boolean = false;
    std::string text;  // a string, or a number's text
    std::vector<Json> items;
    std::vector<std::pair<std::string, Json>> members;

    const Json* find(const std::string& key) const {
        for (const auto& member : members) {
            if (member.first == key) {
                return &member.second;
            }
        }
        return nullptr;
    }
};

struct ParseError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

// Appends one Unicode code point to `out` as UTF-8.
void appendUtf8(unsigned code, std::string& out) {
    if (code < 0x80) {
        out += static_cast<char>(code);
    } else if (code < 0x800) {
        out += static_cast<char>(0xC0 | (code >> 6));
        out += static_cast<char>(0x80 | (code & 0x3F));
    } else if (code < 0x10000) {
        out += static_cast<char>(0xE0 | (code >> 12));
        out += static_cast<char>(0x80 | ((code >> 6) & 0x3F));
        out += static_cast<char>(0x80 | (code & 0x3F));
    } else {
        out += static_cast<char>(0xF0 | (code >> 18));
        out += static_cast<char>(0x80 | ((code >> 12) & 0x3F));
        out += static_cast<char>(0x80 | ((code >> 6) & 0x3F));
        out += static_cast<char>(0x80 | (code & 0x3F));
    }
}

class Parser {
public:
    explicit Parser(const std::string& source) : source_(source) {}

    Json parse() {
        Json value = parseValue();
        skipSpace();
        if (position_ != source_.size()) {
            throw ParseError("text after the JSON value");
        }
        return value;
    }

private:
    const std::string& source_;
    std::size_t position_ = 0;

    void skipSpace() {
        while (position_ < source_.size() && isSpace(source_[position_])) {
            ++position_;
        }
    }

    static bool isSpace(char c) { return c == ' ' || c == '\t' || c == '\r' || c == '\n'; }

    static bool isNumberPart(char c) {
        return (c >= '0' && c <= '9') || c == '-' || c == '+' || c == '.' || c == 'e' || c == 'E';
    }

    char peek() {
        skipSpace();
        if (position_ >= source_.size()) {
            throw ParseError("unexpected end of JSON");
        }
        return source_[position_];
    }

    void expect(char wanted) {
        if (peek() != wanted) {
            throw ParseError(std::string("expected ") + wanted);
        }
        ++position_;
    }

    bool literal(const char* word) {
        std::size_t length = std::strlen(word);
        if (source_.compare(position_, length, word) == 0) {
            position_ += length;
            return true;
        }
        return false;
    }

    Json parseValue() {
        char first = peek();
        Json value;
        if (first == '{') {
            value.kind = Json::Object;
            ++position_;
            if (peek() == '}') {
                ++position_;
                return value;
            }
            while (true) {
                std::string key = parseString();
                expect(':');
                value.members.emplace_back(key, parseValue());
                if (peek() == ',') {
                    ++position_;
                    continue;
                }
                expect('}');
                return value;
            }
        }
        if (first == '[') {
            value.kind = Json::Array;
            ++position_;
            if (peek() == ']') {
                ++position_;
                return value;
            }
            while (true) {
                value.items.push_back(parseValue());
                if (peek() == ',') {
                    ++position_;
                    continue;
                }
                expect(']');
                return value;
            }
        }
        if (first == '"') {
            value.kind = Json::String;
            value.text = parseString();
            return value;
        }
        if (literal("true")) {
            value.kind = Json::Bool;
            value.boolean = true;
            return value;
        }
        if (literal("false")) {
            value.kind = Json::Bool;
            return value;
        }
        if (literal("null")) {
            return value;
        }
        std::size_t start = position_;
        while (position_ < source_.size() && isNumberPart(source_[position_])) {
            ++position_;
        }
        if (position_ == start) {
            throw ParseError("unexpected character in JSON");
        }
        value.kind = Json::Number;
        value.text = source_.substr(start, position_ - start);
        return value;
    }

    // The four hex digits after a \u, read strictly: anything else is not a JSON escape.
    unsigned unicodeUnit() {
        if (position_ + 4 > source_.size()) {
            throw ParseError("short unicode escape");
        }
        unsigned code = 0;
        for (int i = 0; i < 4; ++i) {
            char digit = source_[position_++];
            unsigned value;
            if (digit >= '0' && digit <= '9') {
                value = static_cast<unsigned>(digit - '0');
            } else if (digit >= 'a' && digit <= 'f') {
                value = static_cast<unsigned>(digit - 'a' + 10);
            } else if (digit >= 'A' && digit <= 'F') {
                value = static_cast<unsigned>(digit - 'A' + 10);
            } else {
                throw ParseError("bad hex digit in a unicode escape");
            }
            code = code * 16 + value;
        }
        return code;
    }

    std::string parseString() {
        expect('"');
        std::string out;
        while (true) {
            if (position_ >= source_.size()) {
                throw ParseError("unterminated string");
            }
            char c = source_[position_++];
            if (c == '"') {
                return out;
            }
            if (c != '\\') {
                out += c;
                continue;
            }
            if (position_ >= source_.size()) {
                throw ParseError("unterminated escape");
            }
            char escape = source_[position_++];
            switch (escape) {
                case '"':
                    out += '"';
                    break;
                case '\\':
                    out += '\\';
                    break;
                case '/':
                    out += '/';
                    break;
                case 'b':
                    out += '\b';
                    break;
                case 'f':
                    out += '\f';
                    break;
                case 'n':
                    out += '\n';
                    break;
                case 'r':
                    out += '\r';
                    break;
                case 't':
                    out += '\t';
                    break;
                case 'u': {
                    unsigned code = unicodeUnit();
                    if (code >= 0xDC00 && code <= 0xDFFF) {
                        throw ParseError("unpaired low surrogate");
                    }
                    if (code >= 0xD800 && code <= 0xDBFF) {
                        // A high surrogate is written with its low half as a second escape: one code point.
                        bool hasLowEscape = position_ + 2 <= source_.size() && source_[position_] == '\\' &&
                                            source_[position_ + 1] == 'u';
                        if (!hasLowEscape) {
                            throw ParseError("unpaired high surrogate");
                        }
                        position_ += 2;
                        unsigned low = unicodeUnit();
                        if (low < 0xDC00 || low > 0xDFFF) {
                            throw ParseError("unpaired high surrogate");
                        }
                        code = 0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00);
                    }
                    appendUtf8(code, out);
                    break;
                }
                default:
                    throw ParseError("unknown escape");
            }
        }
    }
};

void writeString(const std::string& text, std::string& out) {
    out += '"';
    for (unsigned char c : text) {
        if (c == '"' || c == '\\') {
            out += '\\';
            out += static_cast<char>(c);
        } else if (c < 0x20) {
            char buffer[8];
            std::snprintf(buffer, sizeof buffer, "\\u%04x", c);
            out += buffer;
        } else {
            out += static_cast<char>(c);
        }
    }
    out += '"';
}

void serialize(const Json& value, std::string& out) {
    switch (value.kind) {
        case Json::Null:
            out += "null";
            break;
        case Json::Bool:
            out += value.boolean ? "true" : "false";
            break;
        case Json::Number:
            out += value.text;
            break;
        case Json::String:
            writeString(value.text, out);
            break;
        case Json::Array:
            out += '[';
            for (std::size_t i = 0; i < value.items.size(); ++i) {
                out += i ? "," : "";
                serialize(value.items[i], out);
            }
            out += ']';
            break;
        case Json::Object:
            out += '{';
            for (std::size_t i = 0; i < value.members.size(); ++i) {
                out += i ? "," : "";
                writeString(value.members[i].first, out);
                out += ':';
                serialize(value.members[i].second, out);
            }
            out += '}';
            break;
    }
}

Json jstr(std::string text) {
    Json value;
    value.kind = Json::String;
    value.text = std::move(text);
    return value;
}

Json object(std::vector<std::pair<std::string, Json>> members) {
    Json value;
    value.kind = Json::Object;
    value.members = std::move(members);
    return value;
}

std::string demangled(const char* name) {
    int status = 0;
    std::unique_ptr<char, void (*)(void*)> text(abi::__cxa_demangle(name, nullptr, nullptr, &status),
                                                std::free);
    return status == 0 && text ? std::string(text.get()) : std::string(name);
}

// The module of the call, and the file it was loaded from in the run container.
Json modulesOf(const Entry& entry, const std::vector<std::string>& roots) {
    if (entry.header[0] == '\0' || entry.root < 0 || static_cast<std::size_t>(entry.root) >= roots.size()) {
        return object({});
    }
    return object({{entry.module, jstr(roots[entry.root] + "/" + entry.header)}});
}

// Runs the call. Only the child process calls this, so anything it throws or does stays in that case.
std::string answer(const Entry& entry, const std::string& id, const Inputs& inputs,
                   const std::vector<std::string>& roots) {
    Json reply = object({{"id", jstr(id)}, {"modules", modulesOf(entry, roots)}});
    try {
        Tagged result = entry.handler(inputs);
        reply.members.emplace_back("outcome", jstr("value"));
        Json value;
        if (result.type == "bool") {
            value.kind = Json::Bool;  // the judge reads a bool as a JSON true or false, never as text
            value.boolean = result.text == "true";
        } else {
            value = jstr(result.text);
        }
        reply.members.emplace_back("value", object({{"type", jstr(result.type)}, {"value", value}}));
    } catch (const Refused& refused) {
        reply.members.emplace_back("outcome", jstr("crash"));
        reply.members.emplace_back("detail", jstr(std::string("input refused: ") + refused.what()));
    } catch (const std::exception& error) {
        reply.members.emplace_back("outcome", jstr("error"));
        reply.members.emplace_back("error", jstr(demangled(typeid(error).name())));
    } catch (...) {
        reply.members.emplace_back("outcome", jstr("error"));
        reply.members.emplace_back("error", jstr("unknown"));
    }
    std::string line;
    serialize(reply, line);
    return line;
}

Json replyWithout(const Entry& entry, const std::string& id, const std::vector<std::string>& roots,
                  const std::string& outcome, const std::string& detail) {
    return object({{"id", jstr(id)},
                   {"modules", modulesOf(entry, roots)},
                   {"outcome", jstr(outcome)},
                   {"detail", jstr(detail)}});
}

std::string signalName(int signal) {
    return std::string("signal ") + std::to_string(signal) + " (" + strsignal(signal) + ")";
}

// Runs one case in a child process, which writes its reply down a pipe. Returns the reply line.
// How reading a case's reply ended: the child closed its end, its time ran out, or polling failed.
enum class ReadOutcome { Closed, TimedOut, Failed };

// Reads the child's reply until it closes the pipe or the case's time runs out.
ReadOutcome readReply(int fd, int caseSeconds, std::string& received) {
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(caseSeconds);
    char buffer[4096];
    while (true) {
        auto left = std::chrono::duration_cast<std::chrono::milliseconds>(deadline -
                                                                          std::chrono::steady_clock::now());
        if (left.count() <= 0) {
            return ReadOutcome::TimedOut;
        }
        pollfd watch{fd, POLLIN, 0};
        int ready = poll(&watch, 1, static_cast<int>(left.count()));
        if (ready < 0 && errno == EINTR) {
            continue;
        }
        if (ready == 0) {
            return ReadOutcome::TimedOut;
        }
        if (ready < 0) {
            return ReadOutcome::Failed;  // the child is stopped and the case reports as a crash
        }
        ssize_t got = read(fd, buffer, sizeof buffer);
        if (got <= 0) {
            return ReadOutcome::Closed;
        }
        received.append(buffer, static_cast<std::size_t>(got));
    }
}

std::string runCase(const Entry& entry, const std::string& id, const Inputs& inputs,
                    const std::vector<std::string>& roots, int caseSeconds) {
    int fds[2];
    if (pipe(fds) != 0) {
        std::string line;
        serialize(replyWithout(entry, id, roots, "crash", "could not start the case"), line);
        return line;
    }
    std::cout.flush();
    pid_t child = fork();
    if (child == 0) {
        // Stray output from the project's code must not reach the protocol on stdout.
        close(fds[0]);
        int devnull = open("/dev/null", O_WRONLY);
        if (devnull >= 0) {
            dup2(devnull, 1);
        }
        std::string line = answer(entry, id, inputs, roots) + "\n";
        std::size_t done = 0;
        while (done < line.size()) {
            ssize_t wrote = ::write(fds[1], line.data() + done, line.size() - done);
            if (wrote <= 0) {
                break;
            }
            done += static_cast<std::size_t>(wrote);
        }
        _exit(0);
    }
    close(fds[1]);

    std::string received;
    ReadOutcome outcome = readReply(fds[0], caseSeconds, received);
    close(fds[0]);
    if (outcome != ReadOutcome::Closed) {
        kill(child, SIGKILL);
    }
    int status = 0;
    waitpid(child, &status, 0);

    std::string line;
    if (outcome == ReadOutcome::TimedOut) {
        serialize(replyWithout(entry, id, roots, "timeout", "the case ran past its time limit"), line);
        return line;
    }
    if (WIFSIGNALED(status)) {
        serialize(replyWithout(entry, id, roots, "crash", signalName(WTERMSIG(status))), line);
        return line;
    }
    if (!received.empty() && received.back() == '\n') {
        received.pop_back();
        return received;
    }
    serialize(replyWithout(entry, id, roots, "crash",
                           "the case exited with status " + std::to_string(WEXITSTATUS(status))),
              line);
    return line;
}

// The inputs of a request, from its `inputs` object of {"type", "value"} pairs.
Inputs inputsOf(const Json* found) {
    Inputs inputs;
    if (found == nullptr) {
        return inputs;
    }
    if (found->kind != Json::Object) {
        throw ParseError("inputs must be an object");
    }
    for (const auto& member : found->members) {
        const Json& tagged = member.second;
        const Json* type = tagged.find("type");
        const Json* value = tagged.find("value");
        if (tagged.kind != Json::Object || type == nullptr || value == nullptr ||
            type->kind != Json::String) {
            throw ParseError("input " + member.first + " is not a tagged value");
        }
        std::string text;
        if (value->kind == Json::String || value->kind == Json::Number) {
            text = value->text;
        } else if (value->kind == Json::Bool) {
            text = value->boolean ? "true" : "false";
        } else {
            throw ParseError("input " + member.first + " has no text value");
        }
        inputs[member.first] = Tagged{type->text, text};
    }
    return inputs;
}

// Names and types as the glue writes a binding's (cpp_glue.py's _names_key): `name:type`, in the map's order
// (sorted by name) and joined by commas.
std::string joinedNames(const std::map<std::string, std::string>& types) {
    std::string names;
    for (const auto& each : types) {
        names += (names.empty() ? "" : ",") + each.first + ":" + each.second;
    }
    return names;
}

// The request's inputs as the glue writes a binding's.
std::string inputNames(const Inputs& inputs) {
    std::map<std::string, std::string> types;
    for (const auto& input : inputs) {
        types[input.first] = input.second.type;
    }
    return joinedNames(types);
}

// The request's declared outputs as the glue writes a binding's. Empty when the request names none.
std::string outputNames(const Json* outputs) {
    std::map<std::string, std::string> types;
    if (outputs != nullptr && outputs->kind == Json::Object) {
        for (const auto& member : outputs->members) {
            const Json* type = member.second.find("type");
            types[member.first] = type != nullptr && type->kind == Json::String ? type->text : "";
        }
    }
    return joinedNames(types);
}

// The row for a call. Several bindings may name one function, so the row with the request's inputs and
// outputs comes first, then the first row with its inputs. Without either, the first row for the call
// answers, and its handler says which input is missing or mistyped.
const Entry* findEntry(const std::string& call, const Inputs& inputs, const std::string& outputs) {
    const std::string names = inputNames(inputs);
    const Entry* sameInputs = nullptr;
    const Entry* sameCall = nullptr;
    for (std::size_t i = 0; i < ENTRY_COUNT; ++i) {
        if (call != ENTRIES[i].call) {
            continue;
        }
        if (sameCall == nullptr) {
            sameCall = &ENTRIES[i];
        }
        if (names != ENTRIES[i].inputs) {
            continue;
        }
        if (outputs == ENTRIES[i].outputs) {
            return &ENTRIES[i];
        }
        if (sameInputs == nullptr) {
            sameInputs = &ENTRIES[i];
        }
    }
    return sameInputs != nullptr ? sameInputs : sameCall;
}

// Answers one request line. A line that is not a request is answered as a crash with no id.
void handle(const std::string& line, const std::vector<std::string>& roots, int caseSeconds) {
    std::string id;
    try {
        Json request = Parser(line).parse();
        if (request.kind != Json::Object) {
            throw ParseError("a request is an object");
        }
        for (const auto& member : request.members) {
            if (member.first != "id" && member.first != "call" && member.first != "inputs" &&
                member.first != "outputs") {
                throw ParseError("unknown request field " + member.first);
            }
        }
        const Json* idField = request.find("id");
        const Json* callField = request.find("call");
        if (idField == nullptr || idField->kind != Json::String || callField == nullptr ||
            callField->kind != Json::String) {
            throw ParseError("a request needs a string id and a string call");
        }
        id = idField->text;
        Inputs inputs = inputsOf(request.find("inputs"));

        const Entry* entry = findEntry(callField->text, inputs, outputNames(request.find("outputs")));
        if (entry == nullptr) {
            std::string text;
            serialize(object({{"cannot_start", jstr("function not found: " + callField->text)}}), text);
            std::cout << text << "\n" << std::flush;
            return;
        }
        if (entry->handler == nullptr) {
            std::string text;
            serialize(object({{"cannot_start", jstr(entry->refusal)}}), text);
            std::cout << text << "\n" << std::flush;
            return;
        }
        std::cout << runCase(*entry, id, inputs, roots, caseSeconds) << "\n" << std::flush;
    } catch (const ParseError& error) {
        std::string text;
        serialize(object({{"id", jstr(id)},
                          {"outcome", jstr("crash")},
                          {"detail", jstr(std::string("request refused: ") + error.what())}}),
                  text);
        std::cout << text << "\n" << std::flush;
    }
}

struct Settings {
    std::vector<std::string> roots;
    int caseSeconds = 5;
};

Settings settingsFrom(const char* text) {
    const std::string source(text);
    Json settings = Parser(source).parse();
    Settings out;
    const Json* roots = settings.find("roots");
    if (roots == nullptr || roots->kind != Json::Array) {
        throw ParseError("settings need a list of roots");
    }
    for (const Json& root : roots->items) {
        if (root.kind != Json::String) {
            throw ParseError("a root is a string");
        }
        out.roots.push_back(root.text);
    }
    const Json* seconds = settings.find("case_seconds");
    if (seconds != nullptr && seconds->kind == Json::Number) {
        out.caseSeconds = std::stoi(seconds->text);
    }
    return out;
}

}  // namespace

int main(int argc, char** argv) {
    // Settings first: a bad argument stops the container before the start line, so the core reports it.
    if (argc < 2) {
        std::cerr << "the adapter needs its settings\n";
        return 2;
    }
    Settings settings;
    try {
        settings = settingsFrom(argv[1]);
    } catch (const std::exception& error) {
        std::cerr << "bad settings: " << error.what() << "\n";
        return 2;
    }
    std::cout << "{\"started\": true}\n" << std::flush;
    std::string line;
    while (std::getline(std::cin, line)) {
        if (!line.empty()) {
            handle(line, settings.roots, settings.caseSeconds);
        }
    }
    return 0;
}
