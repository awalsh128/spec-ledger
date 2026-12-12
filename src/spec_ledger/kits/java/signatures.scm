; Public static methods of top-level classes, with their parameters, return type and the block comment (javadoc)
; just before them. Instance, package-private and private methods are left out: a binding calls a static method
; by its class. Each parameter is a match of its own, grouped by the parameters node it sits in. A method is
; matched once with its comment and once without, and the two matches are merged by the core.

(program
  (class_declaration
    body: (class_body
      (block_comment) @function.docstring
      .
      (method_declaration
        (modifiers) @function.modifiers
        type: (_) @function.returns
        name: (identifier) @function.name
        parameters: (formal_parameters) @function.parameters) @function))
  (#match? @function.modifiers "\\bpublic\\b")
  (#match? @function.modifiers "\\bstatic\\b"))

(program
  (class_declaration
    body: (class_body
      (method_declaration
        (modifiers) @function.modifiers
        type: (_) @function.returns
        name: (identifier) @function.name
        parameters: (formal_parameters) @function.parameters) @function))
  (#match? @function.modifiers "\\bpublic\\b")
  (#match? @function.modifiers "\\bstatic\\b"))

(formal_parameters
  (formal_parameter
    type: (_) @parameter.type
    name: (identifier) @parameter.name) @parameter)
