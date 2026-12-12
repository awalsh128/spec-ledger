; Top-level functions, plain or decorated, with their parameters, return annotation and docstring. Each
; parameter is a match of its own, grouped by the parameters node it sits in. *args and **kwargs are not
; captured, so they are never inputs.

(module
  [
    (function_definition
      name: (identifier) @function.name
      parameters: (parameters) @function.parameters
      return_type: (type)? @function.returns
      body: (block . (expression_statement (string) @function.docstring)?)) @function
    (decorated_definition
      definition: (function_definition
        name: (identifier) @function.name
        parameters: (parameters) @function.parameters
        return_type: (type)? @function.returns
        body: (block . (expression_statement (string) @function.docstring)?))) @function
  ])

(parameters
  [
    (identifier) @parameter.name @parameter
    (typed_parameter (identifier) @parameter.name type: (_) @parameter.type) @parameter
    (default_parameter name: (identifier) @parameter.name) @parameter
    (typed_default_parameter name: (identifier) @parameter.name type: (_) @parameter.type) @parameter
  ])
