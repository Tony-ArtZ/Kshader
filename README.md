# KShader

**Real-time 2.5D Cel Shading & Normal Map Generator for Krita 5.x+**

KShader turns 2D character line art and flat color layers into shaded 3D forms in real time. It automatically generates tangent-space normal maps using an exact Euclidean Distance Transform, features interactive 3D lighting with a spherical gizmo, and writes shaded layers directly into your document hierarchy.

---

## Features

- **3-Pass Lighting Pipeline:** Dedicated Main Light (`soft_light`), Specular/Rim Highlight (`screen`), and Ambient Shadow (`multiply`) passes.
- **10 Lighting Presets:** Standard, Evening, Night, Morning, Simple Light, Faint Backlight, Backlight, Stage Light, Color Light, and High Contrast.
- **Interactive Light Sphere:** 3D spherical gizmo supporting frontal azimuth/elevation and outer rim-light angles.
- **Zero-Lag Debounced Preview:** Real-time proxy feedback during slider/color adjustments without UI freezes.
- **Multi-Tier Normal Generation:**
  - *Tier 1 (Auto):* Exact $O(W \times H)$ Meijster Euclidean Distance Transform + curvature profiles (Spherical Dome, Smooth Organic Bevel, Sharp Chisel).
  - *Tier 2 (Guides):* Paint color-coded directional guides, ridges, and creases that diffuse into the normal field.
  - *Tier 3 (Manual Paint):* Paint directly onto the KShader normal layer and re-import.
- **Hybrid Compute Engine:** Fast C99 native library with OpenGL 3.3 FBO GPU acceleration and pure-Python fallback.

---

## Installation

### Method 1: Download `.zip` (Recommended)

1. Go to the [Releases](https://github.com/Tony-ArtZ/Kshader/releases) page and download **`KShader.zip`**.
2. Open Krita.
3. In the top menu, go to **Tools → Scripts → Import Python Plugin from File…**
4. Select the downloaded **`KShader.zip`**.
5. Restart Krita.
6. Enable the docker: **Settings → Dockers → KShader**.

---

### Method 2: Install via Direct URL / Command Line

You can download the latest release `.zip` directly and install it into Krita's `pykrita` directory.

#### Linux / Flatpak:
```bash
# Download latest KShader.zip
curl -sL https://github.com/Tony-ArtZ/Kshader/releases/latest/download/KShader.zip -o /tmp/KShader.zip

# Extract directly into Krita's pykrita directory
# For standard Linux:
unzip -o /tmp/KShader.zip -d ~/.local/share/krita/pykrita/

# For Flatpak Krita:
unzip -o /tmp/KShader.zip -d ~/.var/app/org.kde.krita/data/krita/pykrita/
```

#### Windows (PowerShell):
```powershell
Invoke-WebRequest -Uri "https://github.com/Tony-ArtZ/Kshader/releases/latest/download/KShader.zip" -OutFile "$env:TEMP\KShader.zip"
Expand-Archive -Path "$env:TEMP\KShader.zip" -DestinationPath "$env:APPDATA\krita\pykrita" -Force
```

Restart Krita and enable **Settings → Dockers → KShader**.

---

### Method 3: Build from Scratch

Prerequisites: Python 3.9+ and a C compiler (`gcc`, `clang`, or MSVC `cl`).

1. Clone the repository:
   ```bash
   git clone https://github.com/Tony-ArtZ/Kshader.git
   cd Kshader
   ```

2. (Optional) Run the verification test suite:
   ```bash
   python3 tests/verify_kshader.py
   ```

3. Build the native shared library and bundle the `.zip`:
   ```bash
   python3 package_plugin.py
   ```

4. Install the generated `KShader.zip` in Krita via **Tools → Scripts → Import Python Plugin from File…** or symlink the folder into your `pykrita` directory for development:
   ```bash
   # Linux dev symlink
   ln -s "$(pwd)" ~/.local/share/krita/pykrita/kshader
   cp kshader.desktop ~/.local/share/krita/pykrita/
   ```

---

## Quick Start

1. Create or open an illustration with at least two layers:
   - **Line Art:** Clean black or dark line strokes on transparency.
   - **Flats:** Base flat color fills with no shading.
2. Open the **KShader** docker (**Settings → Dockers → KShader**).
3. Select your **Line Art** and **Flat Colors** layers in the source dropdowns.
4. Pick a lighting preset (e.g. *Standard* or *Evening*) or drag the **Light Sphere** to set the light direction.
5. Click **Generate / Update Shading**.
6. KShader will create a non-destructive layer group with your shaded passes (`KShader Shadow`, `KShader Main Light`, `KShader Highlight`).

---

## Project Structure

```
Kshader/
├── docker.py               # Main Krita Docker UI
├── kshader.desktop         # Krita desktop service descriptor
├── package_plugin.py       # Multi-platform builder & zip packager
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
