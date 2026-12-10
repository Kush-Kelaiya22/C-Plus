# The C+ Programming Language Specification

**Version:** 2026.12 (`__CPLUS__ == 202612L`)  
**Target Architecture:** `x86_64` (frontend/AST/Sema target-agnostic)  
**Compiler:** `clang+` / `c+` / `clang++ -fcplus` (Clang/LLVM 23.1.7 fork)

---

## 1. Overview & Design Philosophy

C+ is a systems programming language built as a strict, minimal extension over C with zero-overhead compile-time features and seamless C/C++ ABI interoperability:

- **No hidden runtime:** No vtables, no vptrs, no RTTI, no implicit `this` pointer.
- **Seamless C interop:** Global unnamespaced functions and variables use unmangled C linkage; `.c`, `.c+`, and `.cpp` (`clang++ -fcplus`) object files link directly without `extern "C"`.
- **Explicit composition:** `@embed` provides deterministic, offset-0 struct composition without inheritance boilerplate.

---

## 2. File Extensions, Drivers & Predefined Macros

| Item | Behavior |
|---|---|
| Source / Header Extensions | `.c+` (`TY_CPlus`), `.h+` (`TY_CPlusHeader`) |
| Standalone Drivers | `clang+`, `c+` (enable C+ mode with zero CLI flags) |
| C++ Interop Flag | `clang++ -fcplus` (rejected with a driver error on plain `clang`) |
| Predefined Macro | `__CPLUS__` defined as `202612L` in C+ mode |
| Plain C / C++ | `clang` (without `-fcplus`) and `clang++` (without `-fcplus`) are unmodified |

---

## 3. Linkage & Mangling

- **Global unnamespaced functions and variables:** Unmangled C ABI.
- **`namespace` and `template` symbols:** Standard Itanium C++ name mangling (`linkonce_odr` COMDAT for template instantiations).

---

## 4. Lexical & Operator Extensions

C+ adds two new tokens:

1. **`` ` `` (`tok::backtick`) & `` `= `` (`tok::backtickequal`) — Power Operator:**
   - Right-associative infix binary operator (`2 ` 3 ` 2 == 512`).
   - Precedence higher than `*`, `/`, `%` (`3 * 2 ` 4 == 48`).
   - Supports integer and floating-point operands (in `constexpr`/`static_assert` and runtime `x86_64` codegen).
   - Signed negative integer exponents are evaluated in `double` and truncated toward zero into the operand's integer type (`2 ` -1 == 0`, `-1 ` -3 == -1`).
   - Compound assignment: `x `= y`.

2. **`@` (`tok::at`) — Decorator Token:**
   - Used for `@embed` and reserved for future `@` decorators.

---

## 5. Namespaces, `using`, Scoped Enums & Default Arguments

- **`namespace` & `using`:** Lexical scope resolution (`india::rupee()`, `nepal::rupee()`, `using india::rupee;`).
- **No ADL:** Argument-Dependent Lookup is disabled in C+ mode.
- **No Function Overloading:** Declaring two functions with the same name in the same scope is a compile-time redefinition error.
- **Scoped Enums (`enum struct` / `enum class`):** Explicit underlying types with no implicit integer conversions.
- **Positional Default Arguments:** Supported (`void f(int a, int b = 10)`). Named call arguments are forbidden.

---

## 6. Structs, Access Control & `@embed`

- **Access Specifiers:** `public:`, `protected:`, and `private:` are supported inside `struct`.
- **`friend` Access:** Only `friend` functions declared inside a `struct` may access its `private:` members (and `protected:` members of `@embed` bases).
- **Forbidden in C+ Structs:**
  - Member functions
  - `virtual` functions
  - `= delete` functions
  - `this`
  - vtables, vptrs, and RTTI
- **`@embed` Composition & Layout:**
  - `@embed Base;` places all `@embed` base structs contiguously starting at **offset 0** in top-to-bottom declaration order, followed by all non-`@embed` fields in declaration order.
  - Inherited fields are promoted directly into the outer struct; duplicate field names across `@embed` bases and the outer struct are rejected.
  - A pointer to an outer struct converts implicitly to a pointer to any of its `@embed` base structs at any nesting depth (upcasting, `Outer* -> Base*`); converting in the reverse direction (`Base* -> Outer*`) is not allowed implicitly.

---

## 7. Compile-Time Evaluation

- `constexpr`, `constinit`, and `consteval` are supported in C+ mode.

---

## 8. Stack-Array Range-Based `for`

- `for (auto x : arr)` / `for (T* x : arr)` is allowed **only** when `arr` is a stack-allocated array whose size is known at compile time (`isConstantArrayType()`).
- Pointers, heap pointers, and runtime-sized arrays (VLAs) emit a compile error.

---

## 9. Structured Bindings

- `auto [a, b] = expr;` and `const auto [a, b] = expr;` are supported for structs, compile-time-sized arrays, and tuple-like types.

---

## 10. Templates, `requires`, `concept` & Specialization

- `template<...>`, `requires` clauses, and `concept` definitions are supported with `linkonce_odr` COMDAT monomorphization.
- **Strict Function-Template Eligibility:** A templated function is allowed **only** when:
  1. It is declared as a `friend` inside a templated `struct`, **or**
  2. At least one parameter in its parameter list is a templated `struct` (by value, reference, or pointer) parameterized by the function's template parameters.
- Standalone function templates not operating on a templated `struct` (e.g. `template<typename T> T add(T a, T b);` or `template<typename T> T make();`) emit a compile error.
- Explicit (`template<>`) and partial specializations are supported on templated structs and eligible struct-bound functions.

---

## 11. Editor Support

- **VS Code:** `editors/vscode-cplus/` (C/C++ + C+ syntax highlighting, snippets, `@embed`/keyword autocomplete, hover docs, live `clang+ -fsyntax-only` diagnostics).
- **Vim / Neovim:** `editors/vim-cplus/` (filetype detection, syntax, `cpluscomplete#Complete` omnifunc, quickfix `compiler cplus`, Neovim `vim.diagnostic` integration).
