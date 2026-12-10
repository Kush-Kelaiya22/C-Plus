# C+ Vim & Neovim Plugin

Filetype detection, indentation, and syntax highlighting for C+ (`.c+` and `.h+`).

## Install
- **Vim** (`~/.vim`): add `set rtp+=/home/kushk/Vol/MassData/Projects/C+/editors/vim-cplus` to `~/.vimrc`.
- **Neovim** (`lazy.nvim`):
  ```lua
  { dir = "/home/kushk/Vol/MassData/Projects/C+/editors/vim-cplus", config = function() require("cplus").setup() end }
  ```
