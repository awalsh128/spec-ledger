; Free functions in a file, as declarations (headers) or definitions (sources), with the comment just before
; them. A file's functions may sit inside an include guard or a conditional (#ifndef, #if), so each form is
; matched in the file and in such a block. A function in a namespace has @function.scope, and the core names it
; scope::name. Parameters are plain names; a parameter the query cannot name is left out, and the binding is then
; refused. `static` functions are left out by the core (internal linkage). Each function is matched once with its
; comment and once without, and the core merges the two.

(translation_unit
  (comment) @function.docstring
  .
  (declaration
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(translation_unit
  (comment) @function.docstring
  .
  (function_definition
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(translation_unit
  (declaration
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(translation_unit
  (function_definition
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(preproc_ifdef
  (comment) @function.docstring
  .
  (declaration
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(preproc_ifdef
  (comment) @function.docstring
  .
  (function_definition
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(preproc_ifdef
  (declaration
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(preproc_ifdef
  (function_definition
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(preproc_if
  (comment) @function.docstring
  .
  (declaration
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(preproc_if
  (comment) @function.docstring
  .
  (function_definition
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(preproc_if
  (declaration
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(preproc_if
  (function_definition
    type: (_) @function.returns
    declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function)

(namespace_definition
  name: (namespace_identifier) @function.scope
  body: (declaration_list
    (comment) @function.docstring
    .
    (declaration
      type: (_) @function.returns
      declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function))

(namespace_definition
  name: (namespace_identifier) @function.scope
  body: (declaration_list
    (comment) @function.docstring
    .
    (function_definition
      type: (_) @function.returns
      declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function))

(namespace_definition
  name: (namespace_identifier) @function.scope
  body: (declaration_list
    (declaration
      type: (_) @function.returns
      declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function))

(namespace_definition
  name: (namespace_identifier) @function.scope
  body: (declaration_list
    (function_definition
      type: (_) @function.returns
      declarator: (function_declarator
      declarator: (identifier) @function.name
      parameters: (parameter_list) @function.parameters)) @function))

(parameter_declaration
  type: (_) @parameter.type
  declarator: [
    (identifier) @parameter.name
    (reference_declarator (identifier) @parameter.name)
    (pointer_declarator (identifier) @parameter.name)
  ]) @parameter
