if exists("b:did_ftplugin")
  finish
endif
let b:did_ftplugin = 1

setlocal commentstring=//\ %s
setlocal comments=sO:*\ -,mO:*\ \ ,exO:*/,s1:/*,mb:*,ex:*/,://
setlocal cindent
setlocal cinoptions=:0,l1,g0,N-s
setlocal omnifunc=cpluscomplete#Complete
setlocal suffixesadd=.h+,.h,.c+,.c
setlocal include=^\\s*#\\s*include
setlocal formatprg=clang-format\ --assume-filename=file.cpp
silent! compiler cplus
