if exists("current_compiler")
  finish
endif
let current_compiler = "cplus"

CompilerSet makeprg=/home/kushk/Vol/MassData/Projects/C+/build/bin/clang+\ -fsyntax-only\ %:S
CompilerSet errorformat=%f:%l:%c:\ %t%*[^:]:\ %m,%-G%.%#
