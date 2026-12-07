# OFX image effects

For building a C++ image effect that Autograph loads as a modifier. Nothing here has been **tested** by building a plugin.

## What is known

- Autograph is an OFX host. **Observed**: it keeps an OFX load cache and an OpenFX settings file (paths in [environment.md](environment.md)), and `api_guide.md` notes third-party OFX plugins such as `com.redgiant...` appearing in the modifier list.
- Plugins are discovered in `C:\Program Files\Common Files\OFX\Plugins`, the standard OFX location (**inferred** as Autograph's scan path from the plugins already installed there).
- An OFX plugin ships as a `Name.ofx.bundle` folder containing `Contents\Win64\Name.ofx` (**documented**, OpenFX standard).
- An OFX plugin's interface is its parameter list, drawn by the host.

## Primary sources

- OpenFX standard and SDK: https://github.com/AcademySoftwareFoundation/openfx
- OpenFX documentation: https://openfx.readthedocs.io/

## Open questions

- Which OFX API version and which optional suites (OpenGL render, multi-plane, overlay interacts) does Autograph support? Check the host properties from a test plugin.
- Does Autograph scan extra folders, such as `OFX_PLUGIN_PATH` or a path set in `com.leftangle.OpenFXSettings.json`? A user-writable folder would avoid needing administrator rights for each build.
- Does a rebuilt plugin need the load cache cleared before Autograph picks it up?

## Working recipe

Empty. Fill in once tested: toolchain, build command, install step, how to find the effect in Autograph.
