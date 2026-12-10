if exists("b:current_syntax")
  finish
endif

runtime! syntax/c.vim
unlet! b:current_syntax

syn keyword cplusKeyword namespace using template requires concept friend
syn keyword cplusKeyword public protected private constexpr constinit consteval
syn keyword cplusKeyword static_assert alignof enum class auto typename nullptr
syn match   cplusDecorator "@embed\>"
syn match   cplusDecorator "@[A-Za-z_][A-Za-z0-9_]*"
syn match   cplusPowerOp   "`=\|`"
syn keyword cplusConstant  __CPLUS__ true false

hi def link cplusKeyword   Keyword
hi def link cplusDecorator StorageClass
hi def link cplusPowerOp   Operator
hi def link cplusConstant  Constant

let b:current_syntax = "cplus"
