; Top-level functions that are not private, internal or protected, with their parameters, return type and the
; block comment (KDoc) just before them. A Kotlin top-level function is in the class named for its file, which
; the binding's call names. Class members are left out. Each parameter is a match of its own, grouped by the
; parameters node it sits in. A function is matched once with its comment and once without, and the two matches
; are merged by the core. `type` is the grammar's supertype of every written type, so a nullable or function type
; is captured too, and drafting leaves one the kit does not map as TODO. @function.receiver is the type an
; extension function extends, which the core drafts as the first parameter. Its node types are listed because
; the grammar does not give them the supertype there.

(source_file
  (block_comment) @function.docstring
  .
  (function_declaration
    (modifiers)? @function.modifiers
    ([(user_type) (nullable_type) (parenthesized_type)] @function.receiver ".")?
    name: (identifier) @function.name
    (function_value_parameters) @function.parameters
    (":" . (type) @function.returns)?) @function
  (#not-match? @function.modifiers "private|internal|protected"))

(source_file
  (function_declaration
    (modifiers)? @function.modifiers
    ([(user_type) (nullable_type) (parenthesized_type)] @function.receiver ".")?
    name: (identifier) @function.name
    (function_value_parameters) @function.parameters
    (":" . (type) @function.returns)?) @function
  (#not-match? @function.modifiers "private|internal|protected"))

(function_value_parameters
  (parameter
    (identifier) @parameter.name
    (type) @parameter.type) @parameter)
