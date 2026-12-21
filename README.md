# KShader 2.0

KShader is a Krita dock that adds lighting to flat artwork. Start with a single color layer or a group of flats. Drag the light and see the result on the canvas. The original artwork stays on its own layers.

[Download KShader.zip](https://github.com/Tony-ArtZ/Kshader/releases/latest/download/KShader.zip) · [Release notes](https://github.com/Tony-ArtZ/Kshader/releases/tag/v2.0.0)

![The same flat artwork shaded with Anime, Illustration and Realistic looks](public/KShader-looks.png)

## Install

1. Download **KShader.zip** and leave it zipped. In Krita, choose **Tools → Scripts → Import Python Plugin from File…** and select the ZIP.
2. Enable KShader in **Settings → Configure Krita → Python Plugin Manager** if prompted.
3. Restart Krita and open **Settings → Dockers → KShader**.

## Shade a drawing

1. Choose a paint layer, vector layer or group in **Flats**. A group works well for parts that overlap, such as hair in front of a face. Keep the background separate for a clean silhouette. Choose a transparent line layer in **Ink** if you have one.
2. Leave **Look** on **Auto** or choose **Anime** for two tones, **Illustration** for stepped shadows or **Realistic** for soft shading. Auto uses color variation and ink coverage to choose a starting point.
3. Click **Shade artwork**. Drag the dot toward the light source. The center lights the drawing from the front, the edge gives side lighting, and the outer ring adds a rim. Arrow keys fine-tune the direction. Right-click the sphere to reset its position. Choose **Point** to place a light on the miniature of your flats. **Reach** changes how far it spreads.
4. Use **Strength** to fade the lighting and **Volume** to change roundness and shadow length. Click the color swatches to change the light, glint or shadow. Hold **Original** to compare.
5. Click **Update shading** after changing the artwork, layer order or selection. **Refresh** reloads the list of layers. An active selection limits the generated lighting. Clear the selection and update again to shade the whole drawing.

## Balance the lighting

Open **Layer strength** below Volume to adjust **Shadow**, **Main light** and **Highlight** separately. For example, lower Highlight to 40% to soften glare while keeping the shadows intact.

Each slider starts at **100%**. Use **0%** to turn that effect off or increase it up to **150%**. These controls change the generated pixels and leave Krita’s layer opacity settings alone.

![KShader dock with Layer strength expanded](public/KShader-dock.png)

## Choose a starting light

Try **Studio** for general work, **Window** for softer fill or **Noon** for overhead shadows. **Golden hour**, **Rose dusk** and **Moonlight** change the color of both the light and its surroundings. **Rim light** catches the upper left outline, and **Neon** lights the subject from below.

![Eight lighting presets applied to one drawing](public/KShader-presets.png)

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
- The release ZIP includes native libraries for Linux, Windows and macOS. A local build includes the library for the current platform. Without a native library KShader tries a local compiler and can fall back to a slower Python implementation.

## Build and test

From the project root with Python 3.10+ and a C compiler available, run the following commands.

```sh
python3 native/build.py
python3 tests/verify_kshader.py
python3 -m unittest discover -s tests
python3 package_plugin.py
```

The dock tests need PyQt. To exercise the plugin against Krita itself, run the following command in a Krita 5 environment with the project accessible to the runner. The test writes example images under `dist/`.

```sh
PYTHONPATH="$PWD/tests" kritarunner -s krita_smoke -f run
```

## License

[MIT](LICENSE.md)
