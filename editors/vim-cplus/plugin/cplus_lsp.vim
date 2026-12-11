" Vim C+ LSP registration (compatible with prabirshrestha/vim-lsp)
if exists('g:loaded_cplus_lsp')
  finish
endif
let g:loaded_cplus_lsp = 1

let s:plugin_root = expand('<sfile>:p:h:h')
let s:server_path = s:plugin_root . '/server/cplus-lsp'

if executable('python3') && filereadable(s:server_path)
  augroup CPlusVimLsp
    autocmd!
    autocmd User lsp_setup call lsp#register_server({
          \ 'name': 'cplus-lsp',
          \ 'cmd': {server_info->['python3', s:server_path]},
          \ 'allowlist': ['cplus'],
          \ })
  augroup END
endif
