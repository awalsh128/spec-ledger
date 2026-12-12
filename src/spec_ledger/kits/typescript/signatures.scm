; Exported top-level functions declared with `function` (not arrow functions, class methods or async functions,
; which the core also leaves out). Each parameter is a match of its own, grouped by the parameters node.

(program
  (export_statement
    declaration: (function_declaration
      name: (identifier) @function.name
      parameters: (formal_parameters) @function.parameters
      return_type: (type_annotation (_) @function.returns)?)) @function)

(formal_parameters
  [
    (required_parameter pattern: (identifier) @parameter.name type: (type_annotation (_) @parameter.type)) @parameter
    (optional_parameter pattern: (identifier) @parameter.name type: (type_annotation (_) @parameter.type)) @parameter
    (required_parameter pattern: (identifier) @parameter.name) @parameter
    (optional_parameter pattern: (identifier) @parameter.name) @parameter
  ])
