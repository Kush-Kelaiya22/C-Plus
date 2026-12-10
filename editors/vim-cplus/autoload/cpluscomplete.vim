function! cpluscomplete#Complete(findstart, base) abort
  if a:findstart
    let line = getline('.')
    let start = col('.') - 1
    while start > 0 && (line[start - 1] =~# '\k' || line[start - 1] ==# '@')
      let start -= 1
    endwhile
    return start
  endif

  let keywords = [
        \ '@embed', 'namespace', 'using', 'template', 'requires', 'concept',
        \ 'friend', 'public', 'protected', 'private',
        \ 'constexpr', 'constinit', 'consteval', 'static_assert',
        \ 'enum struct', 'enum class', 'struct', 'auto', 'typename',
        \ 'nullptr', '__CPLUS__'
        \ ]
  let res = []
  for kw in keywords
    if empty(a:base) || kw =~# '^' . escape(a:base, '\')
      call add(res, {'word': kw, 'kind': 'k'})
    endif
  endfor

  let seen = {}
  for l in getline(1, '$')
    for tok in split(l, '[^A-Za-z0-9_]\+')
      if len(tok) >= 3 && !has_key(seen, tok) && (empty(a:base) || tok =~# '^' . escape(a:base, '\'))
        let seen[tok] = 1
        call add(res, {'word': tok, 'kind': 'i'})
      endif
    endfor
  endfor
  return res
endfunction
