; Top-level functions that are not private, internal or protected, with their parameters, return type and the
; block comment (KDoc) just before them. A Kotlin top-level function is in the class named for its file, which
; the binding's call names. Class members are left out. Each parameter is a match of its own, grouped by the
; parameters node it sits in. A function is matched once with its comment and once without, and the two matches
; are merged by the core.

(source_file
  (block_comment) @function.docstring
  .
  (function_declaration
    (modifiers)? @function.modifiers
    name: (identifier) @function.name
    (function_value_parameters) @function.parameters
    (":" . (user_type) @function.returns)?) @function
  (#not-match? @function.modifiers "private|internal|protected"))

(source_file
  (function_declaration
    (modifiers)? @function.modifiers
    name: (identifier) @function.name
    (function_value_parameters) @function.parameters
    (":" . (user_type) @function.returns)?) @function
  (#not-match? @function.modifiers "private|internal|protected"))

(function_value_parameters
  (parameter
    (identifier) @parameter.name
    (user_type) @parameter.type) @parameter)
