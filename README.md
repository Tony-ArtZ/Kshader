# KShader

**Real-time 2.5D Cel Shading & Normal Map Generator for Krita 5.x+**

![KShader Demo](./public/Kshader-github.gif)

### Examples

| Example 1 | Example 2 | Example 3 |
| :---: | :---: | :---: |
| ![Example 1](./public/example-1.png) | ![Example 2](./public/example-2.png) | ![Example 3](./public/example-3.png) |

---

## About

KShader turns 2D line art and flat color layers into shaded 3D-lit character art inside Krita without leaving your canvas. It generates tangent-space normal maps directly from your artwork using an exact Euclidean Distance Transform, lets you interactively position 3D frontal and rim lights with a Light Sphere gizmo, and renders non-destructive lighting passes straight into your layer stack.

### Key Highlights
- **3-Pass Lighting Pipeline:** Outputs separate `KShader Shadow` (`multiply`), `KShader Main Light` (`soft_light`), and `KShader Highlight` (`screen`) layers.
- **10 Built-in Presets:** Standard, Evening, Night, Morning, Simple Light, Faint Backlight, Backlight, Stage Light, Color Light, and High Contrast.
- **3-Tier Normal Workflow:** Automatic silhouette/line inflation, optional color-coded directional guide strokes, and direct normal-map painting/re-import.
- **Interactive Light Sphere & Zero-Freeze Preview:** Smooth debounced proxy preview when adjusting sliders, colors, or light direction.
- **Hybrid Compute Engine:** OpenGL 3.3 FBO GPU acceleration with a fast native C99 compute kernel and pure-Python fallback.

---

## Installation

### Method 1: Download `.zip` (Recommended)

1. Go to the [Releases](https://github.com/Tony-ArtZ/Kshader/releases) page and download **`KShader.zip`**.
2. Open Krita.
3. In the top menu, go to **Tools → Scripts → Import Python Plugin from File…**
4. Select the downloaded **`KShader.zip`**.
5. Restart Krita and enable the docker via **Settings → Dockers → KShader**.

### Method 2: Install via Direct URL / Command Line

#### Linux / Flatpak
```bash
# Download latest KShader.zip
curl -sL https://github.com/Tony-ArtZ/Kshader/releases/latest/download/KShader.zip -o /tmp/KShader.zip

# Standard Linux Krita:
unzip -o /tmp/KShader.zip -d ~/.local/share/krita/pykrita/

# Flatpak Krita:
unzip -o /tmp/KShader.zip -d ~/.var/app/org.kde.krita/data/krita/pykrita/
```

#### Windows (PowerShell)
```powershell
Invoke-WebRequest -Uri "https://github.com/Tony-ArtZ/Kshader/releases/latest/download/KShader.zip" -OutFile "$env:TEMP\KShader.zip"
Expand-Archive -Path "$env:TEMP\KShader.zip" -DestinationPath "$env:APPDATA\krita\pykrita" -Force
```

Restart Krita and enable **Settings → Dockers → KShader**.

### Method 3: Build from Scratch

Prerequisites: Python 3.9+ and a C compiler (`gcc`, `clang`, or MSVC `cl`).

1. Clone the repository:
   ```bash
   git clone https://github.com/Tony-ArtZ/Kshader.git
   cd Kshader
   ```
2. *(Optional)* Run the verification tests:
   ```bash
   python3 tests/verify_kshader.py
   ```
3. Compile the native library and bundle `KShader.zip`:
   ```bash
   python3 package_plugin.py
   ```
4. Import `KShader.zip` via **Tools → Scripts → Import Python Plugin from File…**, or symlink for development on Linux:
   ```bash
   ln -s "$(pwd)" ~/.local/share/krita/pykrita/kshader
   cp kshader.desktop ~/.local/share/krita/pykrita/
   ```

---

## How to Use

1. Prepare a document with at least two paint layers:
   - **Line Art:** Clean line strokes on a transparent background.
   - **Flat Colors:** Solid base color fills with no shading.
2. Open **Settings → Dockers → KShader**.
3. Pick your **Line Art** and **Flat Colors** layers under **Source Layers** (click **↻** if you add or rename layers).
4. Click **Generate / Update Shading** to build the normal map and generate your shadow, main light, and highlight layers.
5. Drag the **Light Sphere**, choose a **Preset**, or tweak **Shading Style** sliders to refine the look in real time.
6. *(Optional)* Switch to **Guide Strokes** to steer normals on specific areas (e.g., flatten a face plane or add a crease), then click **Recompute Normals from Guides**.
7. When satisfied, click **Bake & Clean Guides** to remove helper layers (`KShader Guides` / `KShader Normal Map`) while keeping your lighting layers.

---

## Settings & Modes Reference

### 1. Workflow Tabs (Normal Map Generation)

- **Auto** — Generates 3D normals automatically from your line art and flat fills:
  - **Curvature Profile:**
    - *Spherical Dome:* Classic rounded 3D inflation with steep edge slopes so shadows connect cleanly to line art.
    - *Smooth Bevel:* Softer organic character bevel (`d^0.6`) with gradual falloff.
    - *Sharp Chisel:* Angular ridge profile controlled by Chisel Gamma.
  - **Chisel Gamma:** Controls bevel sharpness when *Sharp Chisel* is selected.
  - **Inflation Radius:** How far (`px`) the 3D height field inflates inward from edges.
  - **Relief Depth:** Overall steepness/depth of the generated 3D volume.
  - **Edge Smoothing:** Gaussian smoothing applied to the elevation field to remove jagged distance steps.
  - **Line Threshold:** Minimum line-art alpha treated as a hard silhouette/edge boundary.
  - **Flat Edge Sens.:** Color difference sensitivity for detecting edges between flat color regions.

- **Guide Strokes** — Paint hints on the `KShader Guides` layer to override auto-generated normals:
  - **Ridge / Crease:** Boosts an outward ridge crest or carves a sharp fold/discontinuity.
  - **Flatten:** Pins an area to a flat front-facing surface `(0, 0, 1)`.
  - **Tilt Up / Down / Left / Right:** Steers the surface normal 45° in the chosen direction.
  - **Guide Influence:** Blends between automatic normals and painted guide strokes.
  - **Recompute Normals from Guides:** Re-runs normal diffusion using your painted guides.

- **Normal Map** — Direct normal-map controls:
  - **Show Normal Layer:** Toggles visibility of the `KShader Normal Map` layer.
  - **DirectX (-Y):** Flips the green channel between OpenGL (`+Y` up) and DirectX (`-Y` down) conventions.
  - **Normal Strength / Normal Blur:** Scales normal intensity and applies post-generation smoothing.
  - **Import Edits from Normal Layer:** Decodes manual brush edits painted onto `KShader Normal Map` back into the active relighting field.
  - **Export Normal PNG...:** Saves the generated normal map as a PNG file.

### 2. Light Sphere & Palette

- **Preset:** Applies curated color, angle, and shading setups (switches to `— Custom —` on manual edits).
- **Light Sphere:** Drag inside the inner circle for frontal azimuth/elevation; drag into the outer ring for rim/backlighting.
- **Main Light / Highlight / Shadow Colors:** Color pickers for each of the three lighting passes.
- **Main Light / Highlight / Shadow Opacity:** Intensity and opacity sliders for each generated lighting layer.
- **Reset Light:** Resets the light direction back to the default top-left angle.

### 3. Shading Style

- **Smooth:** Continuous, soft 3D gradient shading.
- **Cel (2-Tone):** Crisp anime cel shading with a single shadow/lit cutoff.
- **Cel (3-Tone):** Adds a mid-shadow step between lit and deep-shadow regions.
- **Shadow Threshold:** Controls how much of the surface falls into shadow.
- **Softness / Feather:** Adjusts terminator edge softness (broad falloff in *Smooth* mode, anti-aliased edge crispness in *Cel* modes).
- **Highlight Thresh:** Controls how small and concentrated the specular/rim highlight area is.
- **Terminator Wrap:** Wraps light slightly past the 90° terminator for softer character falloff.

### 4. Engine & Actions

- **Force CPU:** Forces the native C99 CPU backend instead of OpenGL GPU acceleration.
- **Generate / Update Shading:** Rebuilds edges, normals, and all lighting layers from the source layers.
- **Bake & Clean Guides:** Removes temporary guide/normal helper layers once shading is finalized.

---

## Project Structure

```
Kshader/
├── docker.py               # Main Krita Docker UI
├── kshader.desktop         # Krita desktop service descriptor
├── package_plugin.py       # Multi-platform builder & zip packager
├── public/                 # Demo media assets
├── engine/
│   ├── pipeline.py         # Pipeline orchestrator & dirty tracking
│   ├── cpu_backend.py      # ctypes bridge & C99 fallback
│   ├── gl_backend.py       # OpenGL 3.3 FBO GPU compute
│   └── krita_bridge.py     # Non-destructive layer hierarchy management
├── native/
│   ├── kshader_core.c      # C99 compute kernel (EDT, normals, relighting)
│   └── build.py            # Cross-platform compiler wrapper
├── shaders/                # GLSL 330 core shaders
├── widgets/                # LightSphere & ColorButton Qt widgets
└── tests/
    └── verify_kshader.py   # Standalone headless verification test suite
```

---

## License

This project is licensed under the [MIT License](LICENSE.md).
