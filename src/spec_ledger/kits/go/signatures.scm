; Exported top-level functions without type parameters: the ones a binding can call. Methods are another node.
; Each pattern reads one part of a function, and the core merges the matches: the function itself, its doc comment,
; its result when that is one type, and its result when that is `(T, error)`. The last is read as T, because the
; error is an outcome and not an output. Any other result list is left for the person.

(source_file
  (function_declaration
    name: (identifier) @function.name
    !type_parameters
    parameters: (parameter_list) @function.parameters) @function
  (#match? @function.name "^[A-Z]"))

(source_file
  (comment)+ @function.docstring
  .
  (function_declaration
    name: (identifier) @function.name
    !type_parameters
    parameters: (parameter_list) @function.parameters) @function
  (#match? @function.name "^[A-Z]"))

(source_file
  (function_declaration
    name: (identifier) @function.name
    !type_parameters
    parameters: (parameter_list) @function.parameters
    result: (_) @function.returns) @function
  (#match? @function.name "^[A-Z]")
  (#not-match? @function.returns "^\\("))

(source_file
  (function_declaration
    name: (identifier) @function.name
    !type_parameters
    parameters: (parameter_list) @function.parameters
    result: (parameter_list
      .
      (parameter_declaration type: (_) @function.returns)
      .
      (parameter_declaration type: (type_identifier) @function.error)
      .)) @function
  (#match? @function.name "^[A-Z]")
  (#eq? @function.error "error"))

(parameter_declaration
  name: (identifier) @parameter.name
  type: (_) @parameter.type) @parameter

; `parts ...string` is a list, which its type alone does not say, so the type is left for the person.
(variadic_parameter_declaration
  name: (identifier) @parameter.name) @parameter

; Package variables: a binding can list one, such as ErrExpired, as an error.
(source_file (var_declaration (var_spec name: (identifier) @variable)))
(source_file (var_declaration (var_spec_list (var_spec name: (identifier) @variable))))

; Functions with type parameters, by name: a binding cannot call one, because it does not say which type to
; use.
(source_file (function_declaration name: (identifier) @function.generic type_parameters: (_)))

; The package's name: `main` cannot be imported.
(source_file (package_clause (package_identifier) @package))
