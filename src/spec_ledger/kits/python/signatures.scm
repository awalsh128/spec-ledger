; Top-level functions, plain or decorated, with their parameters, return annotation and docstring. Each
; parameter is a match of its own, grouped by the parameters node it sits in. *args and **kwargs are captured
; only as parameter.rest, so they are never inputs.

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

(parameters
  [
    (list_splat_pattern) @parameter.rest
    (dictionary_splat_pattern) @parameter.rest
    (typed_parameter [(list_splat_pattern) (dictionary_splat_pattern)] @parameter.rest)
    (positional_separator) @parameter.by_position
  ])

; Top-level classes. The patterns below also match nested classes, which the core drops: it keeps a match only
; when its class node is one of these.

(module
  [
    (class_definition) @class.top
    (decorated_definition definition: (class_definition) @class.top)
  ])

; Methods, plain or decorated, in the same shape as functions, with the class they are in. The constructor is
; not one of them.

(class_definition
  name: (identifier) @class.name
  body: (block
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
  (#not-match? @function.name "^__(init|new)__$")) @class

; What a method's decorators make it: static and class methods need no object, and a property is not called.

(class_definition
  body: (block (decorated_definition (decorator (_) @decorator)) @method.static)
  (#eq? @decorator "staticmethod"))

(class_definition
  body: (block (decorated_definition (decorator (_) @decorator)) @method.class)
  (#eq? @decorator "classmethod"))

(class_definition
  body: (block (decorated_definition (decorator (_) @decorator)) @method.property)
  (#match? @decorator "^(abc\\.|functools\\.)?(abstract|cached_)?property$|\\.(getter|setter|deleter)$"))

; Where an object's inputs come from: the class's own __init__, or a dataclass's fields.

(class_definition
  body: (block
    [
      (function_definition name: (identifier) @name parameters: (parameters) @class.constructor)
      (decorated_definition
        definition: (function_definition name: (identifier) @name parameters: (parameters) @class.constructor))
    ])
  (#eq? @name "__init__")) @class

(decorated_definition
  (decorator) @decorator
  definition: (class_definition) @class @class.dataclass
  (#match? @decorator "^@(dataclasses\\.)?dataclass\\b")
  (#not-match? @decorator "init *= *False"))

(class_definition
  body: (block
    (expression_statement
      (assignment left: (identifier) @field.name type: (type) @field.type) @field))
  (#not-match? @field.type "ClassVar|KW_ONLY")
  (#not-match? @field "init *= *False")) @class

; A constructor that comes from somewhere else: a base class, another decorator or __new__.

(class_definition
  superclasses: (argument_list (_) @base)
  (#not-eq? @base "object")) @class @class.made_elsewhere

(decorated_definition
  (decorator) @decorator
  definition: (class_definition) @class @class.made_elsewhere
  (#not-match? @decorator "^@(dataclasses\\.)?dataclass\\b"))

(decorated_definition
  (decorator) @decorator
  definition: (class_definition) @class @class.made_elsewhere
  (#match? @decorator "init *= *False"))

(class_definition
  body: (block (function_definition name: (identifier) @name))
  (#eq? @name "__new__")) @class @class.made_elsewhere
