// The Go kit's adapter. It reads one JSON request per line on stdin and writes one reply per line, after a start
// line. It holds none of the project's code: each case runs in a process of its own, the `cases` program beside
// this one. So a panic, an exit or a timeout ends that case alone, and nothing the project prints while it loads
// or runs reaches the protocol.
//
// Settings arrive as the one argument: {"roots": [...], "case_seconds": N, ...}, and are passed on to each case.
package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
)

// maxErrorText is how much of a case's stderr is kept to say why it crashed.
const maxErrorText = 64 * 1024

// request is checked here for its shape. The case reads the same line for its contents.
type request struct {
	ID      string                     `json:"id"`
	Call    string                     `json:"call"`
	Inputs  map[string]json.RawMessage `json:"inputs"`
	Outputs json.RawMessage            `json:"outputs"`
}

// reply is an answer the adapter gives itself, for a case that gave none.
type reply struct {
	ID      string          `json:"id"`
	Modules json.RawMessage `json:"modules,omitempty"`
	Outcome string          `json:"outcome"`
	Detail  string          `json:"detail"`
}

// limitedText keeps the start of what is written to it and drops the rest.
type limitedText struct{ bytes.Buffer }

func (l *limitedText) Write(text []byte) (int, error) {
	if room := maxErrorText - l.Len(); room > 0 {
		l.Buffer.Write(text[:min(room, len(text))])
	}
	return len(text), nil
}

func main() {
	if len(os.Args) != 2 {
		fail("the adapter needs its settings")
	}
	var settings struct {
		CaseSeconds float64 `json:"case_seconds"`
	}
	if err := json.Unmarshal([]byte(os.Args[1]), &settings); err != nil {
		fail("bad settings: " + err.Error())
	}
	limit := time.Duration(settings.CaseSeconds * float64(time.Second))
	program, err := os.Executable()
	if err != nil {
		fail(err.Error())
	}
	cases := filepath.Join(filepath.Dir(program), "cases")

	// The runner matches this line byte for byte.
	fmt.Println(`{"started": true}`)
	lines := bufio.NewReader(os.Stdin)
	for {
		line, err := lines.ReadBytes('\n')
		if line = bytes.TrimSpace(line); len(line) > 0 {
			os.Stdout.Write(append(answer(cases, line, limit), '\n'))
		}
		if err != nil {
			return
		}
	}
}

func fail(reason string) {
	fmt.Fprintln(os.Stderr, reason)
	os.Exit(2)
}

// answer gives the reply line for one request line.
func answer(cases string, line []byte, limit time.Duration) []byte {
	var asked request
	decoder := json.NewDecoder(bytes.NewReader(line))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&asked); err != nil {
		return encoded(reply{ID: asked.ID, Outcome: "crash", Detail: "request refused: " + err.Error()})
	}
	modules, answered, problem := runCase(cases, line, limit)
	if answered != nil {
		return answered
	}
	outcome := "crash"
	// A case that never said where its module is was stopped while the project loaded, before the call began.
	if errors.Is(problem, errTimeout) && modules != nil {
		outcome = "timeout"
	}
	return encoded(reply{ID: asked.ID, Modules: modules, Outcome: outcome, Detail: problem.Error()})
}

func encoded(value reply) []byte {
	line, err := json.Marshal(value)
	if err != nil {
		fail(err.Error())
	}
	return line
}

var errTimeout = errors.New("the case ran past its time limit")

// runCase runs one case in a new process. The process writes two lines to its file descriptor 3: where the
// module is, then its reply. Without a reply, the error says what ended the case.
func runCase(cases string, line []byte, limit time.Duration) (modules, answered []byte, problem error) {
	reader, writer, err := os.Pipe()
	if err != nil {
		return nil, nil, err
	}
	defer reader.Close()
	var errorText limitedText
	command := exec.Command(cases, os.Args[1])
	command.Stdin = bytes.NewReader(line)
	command.Stderr = &errorText
	command.ExtraFiles = []*os.File{writer}
	command.SysProcAttr = &syscall.SysProcAttr{Setpgid: true}
	// A process the project started can hold stderr open after the case has ended.
	command.WaitDelay = time.Second
	err = command.Start()
	writer.Close()
	if err != nil {
		return nil, nil, fmt.Errorf("the case did not start: %w", err)
	}

	// The read below stops at the limit, and the whole process group goes with the case.
	reader.SetReadDeadline(time.Now().Add(limit))
	replies := bufio.NewReader(reader)
	modules, err = readLine(replies)
	if err == nil {
		answered, err = readLine(replies)
	}
	exitedByItself := errors.Is(err, io.EOF)
	if exitedByItself {
		// The process is ending by itself. Waiting first keeps its exit status and all of its stderr.
		command.Wait()
	}
	syscall.Kill(-command.Process.Pid, syscall.SIGKILL)
	if !exitedByItself {
		command.Wait()
	}
	switch {
	case err == nil:
		return modules, answered, nil
	case errors.Is(err, os.ErrDeadlineExceeded):
		return modules, nil, errTimeout
	}
	return modules, nil, errors.New(whyEnded(errorText.String(), command.ProcessState))
}

// readLine reads one whole line without its end, or nil and an error.
func readLine(from *bufio.Reader) ([]byte, error) {
	line, err := from.ReadBytes('\n')
	if err != nil {
		return nil, err
	}
	return bytes.TrimSuffix(line, []byte("\n")), nil
}

// whyEnded is the Go runtime's own message when there is one, and the exit status otherwise.
func whyEnded(errorText string, state *os.ProcessState) string {
	for _, line := range strings.Split(errorText, "\n") {
		if strings.HasPrefix(line, "panic: ") || strings.HasPrefix(line, "fatal error: ") {
			return line
		}
	}
	return "the case ended without an answer: " + state.String()
}
