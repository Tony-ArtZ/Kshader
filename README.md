# KShader 2.0

KShader is a Krita dock that adds lighting to flat artwork. Start with a single color layer or a group of flats. Drag the light and see the result on the canvas. The original artwork stays on its own layers.

[Download KShader.zip](https://github.com/Tony-ArtZ/Kshader/releases/latest/download/KShader.zip) · [Release notes](https://github.com/Tony-ArtZ/Kshader/releases/tag/v2.0.0) · [Latest builds](https://github.com/Tony-ArtZ/Kshader/actions/workflows/release.yml?query=branch%3Amain)

![Evie before shading and with the Anime, Illustration and Realistic looks under the same light](public/KShader-looks.png)

Every example here uses two layers from `evie-chibi.kra`. **Color** supplies the flats and **Line-art** supplies the ink. The hidden background stays out of the calculation. To compare the three looks, start with **Window** and set **Volume** to **85%**. Watch how the shadow under the fringe changes from a crisp edge to a soft gradient.

Open the larger renders of [Anime](public/example-1.png), [Illustration](public/example-2.png) or [Realistic](public/example-3.png).

## Install

Choose **one** of these methods in Krita on your computer.

### Option 1 — Install from the web

1. Go to **Tools → Scripts → Import Python Plugin from Web…**
2. Paste this link and click **OK**.

   ```text
   https://github.com/Tony-ArtZ/Kshader/releases/download/v2.0.0/KShader.zip
   ```

3. Krita may look frozen for a moment while it downloads and installs KShader. Leave it open and wait for the confirmation.

### Option 2 — Install from a file

1. [Download KShader.zip](https://github.com/Tony-ArtZ/Kshader/releases/latest/download/KShader.zip). Keep it zipped.
2. In Krita, go to **Tools → Scripts → Import Python Plugin from File…**
3. Select **KShader.zip** and click **Open**.

### Open KShader

1. Click **Yes** when Krita asks to activate the plugin. If you missed the prompt, go to **Settings → Configure Krita → Python Plugin Manager** and check **KShader**.
2. Restart Krita.
3. Go to **Settings → Dockers → KShader** to open the panel.

## Shade a drawing

1. Choose a paint layer, vector layer or group in **Flats**. A group works well for parts that overlap, such as hair in front of a face. Keep the background separate for a clean silhouette. Choose a transparent line layer in **Ink** if you have one.
2. Leave **Look** on **Auto** or choose **Anime** for two tones, **Illustration** for stepped shadows or **Realistic** for soft shading. Auto uses color variation and ink coverage to choose a starting point.
3. Click **Shade artwork**. Drag the dot toward the light source and watch the result on the canvas.
4. Use **Strength** to fade the lighting and **Volume** to change roundness and shadow length. Click the color swatches to change the light, glint or shadow. Hold **Original** to compare.
5. Click **Update shading** after changing the artwork, layer order or selection. **Refresh** reloads the list of layers. An active selection limits the generated lighting. Clear the selection and update again to shade the whole drawing.

## Move the light

With **Directional** selected, drag the dot from right to left. Watch the highlight travel across Evie's hair and the shadows change sides on her face. Each frame below is a fresh render using **Realistic** and the **Studio** colors.

![Evie's shading follows the moving dot on the directional light sphere](public/Kshader-github.gif)

The center of the sphere lights the drawing from the front. The edge gives side lighting and the outer ring adds a rim. Use the arrow keys for small adjustments or right-click to reset the direction.

For a bright outline, try **Rim light**. To pick out just one ponytail, choose **Golden hour**, switch to **Point** and set **Reach** to **52%**. Drag the dot between the two ponytails on the thumbnail. The last two panels show the same light moved from left to right.

![Rim lighting on Evie's silhouette, then a warm point light on her left and right ponytails](public/KShader-lights.png)

## Balance the lighting

Open **Layer strength** below Volume to adjust **Shadow**, **Main light** and **Highlight** separately. For example, lower Highlight to 40% to soften glare while keeping the shadows intact.

Each slider starts at **100%**. Use **0%** to turn that effect off or increase it up to **150%**. These controls change the generated pixels and leave Krita’s layer opacity settings alone.

![Evie lit from the right beside the dock with Shadow and Main light at 100% and Highlight at 40%](public/KShader-dock.png)

## Choose a starting light

Try **Studio** for general work, **Window** for softer fill or **Noon** for overhead shadows. **Golden hour**, **Rose dusk** and **Moonlight** change the color of both the light and its surroundings. **Rim light** catches the upper left outline, and **Neon** lights the subject from below.

![Evie in the Anime look with Studio, Window, Noon, Golden hour, Moonlight, Rose dusk, Rim light and Neon lighting](public/KShader-presets.png)

The three swatches in each menu entry show shade, light and glint. Choosing a built-in preset keeps the current look, selects directional lighting and returns Strength, Volume and all three layer strengths to 100%. **Reset** restores Studio.

**Save** stores your current lighting, layer strengths and look as a named preset. The last applied settings and input choices are stored with the document when you save a KRA file.

## Fix an overlap or finish by hand

The renderer estimates depth from color boundaries, ink, contour junctions and the order of visible layers within the selected group. It can mistake a color change for an overlap or merge two similar shapes. Put ambiguous parts on separate layers in a group, or use **Refine** after shading.

| Action | What to paint |
| --- | --- |
| Raise | Make a mark inside the shape that should come forward. |
| Lower | Mark the shape that should sit farther back. |
| Protect | Paint over the exact pixels to leave unshaded. |
| Touch-ups | Paint final details on a separate layer that survives updates. |

Use your usual brush and any color for Raise, Lower or Protect. Only opacity matters. Click **Apply marks** to hide the marks and update the result. Select the same button again and erase the marks to remove a correction. Opposing marks on one shape can cancel out.

Each source has a **KShader Output** group. The Shadow, Main Light and Highlight layers are replaced on each render. Keep hand-painted work on **Touch-ups**. Choose a source without a KShader Output group inside it to avoid shading an existing result twice.

## Rendering and compatibility

- Use RGB/Alpha documents with 8-bit or 16-bit integer channels. The renderer works at 8-bit precision internally.
- Lighting changes reuse the estimated surface. Changes to Protect or the selection also reuse it when the artwork, ink and depth inputs match. Changes to the image or look rebuild the surface.
- Large renders run in the background. Reading source layers, writing results and refreshing the canvas still use Krita's main thread. Large groups and high-resolution documents can take time. Dragging uses a reduced preview, followed by a full render on release.
- Native C code uses multiple CPU threads for lighting and preview resizing. OpenGL 3.3 can accelerate contact shading and reflected color on larger canvases. CPU rendering is available when OpenGL is unavailable.
- The accelerated build includes native libraries for Linux, Windows and macOS. If the library is missing or cannot load, KShader automatically renders in Python. The Python renderer is slower on large canvases and shading can differ slightly from the accelerated examples above.

## Build and test

From the project root, use Python 3.10+ to build **KShader-python.zip** and test the packaged renderer with only the standard library.

```sh
python3 package_plugin.py --python-only
python3 -S tests/test_portable.py
```

For an accelerated **KShader.zip** built for your platform, use a C compiler. The offscreen dock tests also use PyQt.

```sh
python3 native/build.py
python3 tests/verify_kshader.py
python3 -m unittest discover -s tests
python3 package_plugin.py
```

To exercise the plugin inside Krita, run this in a Krita 5 environment with the project accessible to the runner.

```sh
PYTHONPATH="$PWD/tests" kritarunner -s krita_smoke -f run
```

To reproduce the example sheets, supply a local copy of the artwork with top-level **Color** and **Line-art** layers. The script renders in a temporary document and writes PNGs under `dist/examples/`. Set `KSHADER_DEMO_FRAMES=1` to also export the 60 frames of the light loop.

```sh
KSHADER_EXAMPLE_KRA="/path/to/evie-chibi.kra" PYTHONPATH="$PWD/tests" kritarunner -s portrait -f run
```

## License

[MIT](LICENSE.md)
