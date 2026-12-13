# Building Lutra

The native browser uses the published Servo 0.7.0 crate. Earlier builds failed before compilation because Cargo attempted to check out the entire upstream repository on Windows, including long paths in the web platform tests.

The CI workflow uses Windows Server 2022 with Visual Studio 2022, a short target directory, Git long-path support, Rust 1.97.1 and LLVM 20.1.8. This matches the Visual Studio generation and LLVM series used by Servo's upstream Windows workflow. The previous build used Visual Studio 2026 with LLVM 20, which failed in mozangle because the C++ standard library headers required Clang 22 or newer. CI now checks that Clang can parse a standard C++ header before compiling Servo. Build concurrency is limited to two Cargo jobs to reduce build-machine memory pressure. This is unrelated to browser runtime RAM use.

Both Cargo lockfiles are checked in. Native builds use `--locked` and Rust 1.97.1. Compiler, SDK and native build tools also affect the resulting binary. SHA-256 hashes support integrity checks; they are not signatures.

The current browser is experimental. A successful CI run is not a security audit or a rendering test.

The packaged executable is also tested in a real window using `--smoke-startup`. It must initialize the engine and graphics context, submit its first interface frame, remain running briefly and exit cleanly. This checks startup, not web-page rendering or pixel correctness. Hosted runners may lack a usable graphics environment. The normal Windows package is uploaded only after the window startup check passes. A failed startup package is retained separately for diagnosis. Startup diagnostics are uploaded separately.

To diagnose a local startup failure, run `start-lutra-diagnostic.bat` from the extracted package. It saves a local log and displays the exit code. No log is sent by the browser. Review its contents before sharing it.

On Windows, Servo uses ANGLE to provide EGL and OpenGL ES. The two DLLs, `libEGL.dll` and `libGLESv2.dll`, are generated inside the mozangle build directory. The build script stages the matching pair beside the executable and fails if the pair is missing or ambiguous. The package checks that both files are present. The executable checks their presence before creating its graphics context. A file-presence check does not establish that a library can be loaded on every system.

## Local build

Use the x64 Visual Studio 2022 C++ tools, a Windows SDK, CMake, Rust and LLVM 20.1.8. The [Servo Windows guide](https://book.servo.org/building/windows.html) lists the upstream requirements. Set `LIBCLANG_PATH` to LLVM's `bin` folder if it is not on PATH. The build script also recognizes a portable LLVM distribution in `.tools/llvm/bin` and the CMake bundled with Visual Studio. Build dependencies stay outside the Windows package.

`build.bat` builds the native browser. `build-all.bat` builds and launches it. `scripts/package.ps1` copies the executable as `Lutra.exe`, stages the required ANGLE DLLs, runs configuration/startup/offline rendering checks and creates the ZIP with hashes. `build-shell.bat` builds only the superseded interface prototype.

`servo-preview.exe --test-page` opens the offline rendering fixture without automatically exiting, for native input and layout checks. It intercepts fixture loads and cancels other resource loads. Set `LUTRA_PROFILE_DIR` to a test directory to keep UI persistence tests separate from your own profile.
