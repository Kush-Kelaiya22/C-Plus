# C+ Programming Language & Compiler (`clang+` / `c+`)

C+ (`__CPLUS__ == 202612L`) is a systems programming language built on Clang/LLVM 23.1.7 targeting `x86_64`, featuring `@embed` offset-0 struct composition, `` ` `` / `` `= `` power operators, `namespace`/`using`, `enum struct`/`enum class`, `constexpr`/`constinit`/`consteval`, stack-array range-based `for`, structured bindings, `concept`/`requires`/templates, and seamless C/C++ ABI interoperability without `extern "C"`.

See [SPEC.md](SPEC.md) for the full language specification.

---

## 1. Install Prebuilt Binaries (`x86_64` Linux)

Download `cplus-v1.0.0-linux-x86_64.tar.gz` from the **v1.0.0** GitHub Release:

```bash
tar -xzf cplus-v1.0.0-linux-x86_64.tar.gz
export PATH="$PWD/cplus-v1.0.0-linux-x86_64/bin:$PATH"
clang+ --version
```

Compile and run a C+ program:
```bash
clang+ -fuse-ld=lld hello.c+ -lm -o hello
./hello
```

---

## 2. Build from Source

```bash
cmake -S llvm -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_C_COMPILER=clang \
  -DCMAKE_CXX_COMPILER=clang++ \
  -DLLVM_ENABLE_PROJECTS="clang;lld" \
  -DLLVM_TARGETS_TO_BUILD="X86" \
  -DLLVM_TOOL_LLVM_DRIVER_BUILD=ON \
  -DLLVM_INCLUDE_TESTS=ON

ninja -C build clang lld FileCheck not count llvm-config
./build/bin/llvm-lit -v clang/test/CPlus
```

---

## 3. Quick-Start Example

```bash
./build/bin/clang -c examples/cplus_finance_app/tax.c -o examples/cplus_finance_app/tax.o
./build/bin/clang+ -c examples/cplus_finance_app/ledger.c+ -o examples/cplus_finance_app/ledger.o
./build/bin/clang+ -c examples/cplus_finance_app/main.c+ -o examples/cplus_finance_app/main.o
./build/bin/clang -fuse-ld=lld examples/cplus_finance_app/tax.o examples/cplus_finance_app/ledger.o examples/cplus_finance_app/main.o -lm -o examples/cplus_finance_app/ledger_app
./examples/cplus_finance_app/ledger_app
```

---

## 4. Editor Setup

### VS Code (`editors/vscode-cplus/`)
Provides C/C++ + C+ syntax highlighting, snippets, `@embed`/keyword autocomplete, hover docs, and live `clang+ -fsyntax-only` diagnostics.
```bash
mkdir -p ~/.vscode/extensions
cp -r editors/vscode-cplus ~/.vscode/extensions/cplus.cplus-language-0.1.0
```
Reload VS Code (`Developer: Reload Window`).

### Vim & Neovim (`editors/vim-cplus/`)
Provides `.c+`/`.h+` filetype detection, syntax highlighting, `cpluscomplete#Complete` omnifunc, quickfix `compiler cplus`, and Neovim `vim.diagnostic` integration.
- **Vim (`~/.vimrc`):**
  ```vim
  set rtp+=/path/to/C+/editors/vim-cplus
  ```
- **Neovim (`lazy.nvim`):**
  ```lua
  {
    dir = "/path/to/C+/editors/vim-cplus",
    config = function()
      require("cplus").setup({ compiler = "/path/to/clang+" })
    end,
  }
  ```
