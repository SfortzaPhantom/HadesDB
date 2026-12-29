"""Unity material metadata and PNGs for the local Aether Gazer viewer."""

from io import BytesIO

from PIL import Image


_DIFFUSE = ("_BaseMap", "_MainTex", "_BaseColorMap", "_AlbedoTex", "_DiffuseTex", "_MainPlusTex")


def _unit(value):
    return max(0.0, min(1.0, value))


def describe(obj, resolve):
    """Resolve texture PPtrs relative to the material's own serialized file.

    Shader variants in a single bundle may retain stale properties from older
    shaders. Use the actual diffuse slot to pick the corresponding tint.
    """
    mat = obj.read()
    props = mat.m_SavedProperties
    floats = dict(props.m_Floats)
    colors = dict(props.m_Colors)
    keywords = set(mat.m_ValidKeywords or ())
    queue = mat.m_CustomRenderQueue
    slots = {}
    for name, env in props.m_TexEnvs:
        if env.m_Texture.m_PathID:
            ref = resolve(env.m_Texture)
            if ref:
                slots[name] = (ref, env)

    diffuse = next((name for name in _DIFFUSE if name in slots), None)
    # Modern pupil highlights are a separate layer over the iris. Use its
    # original highlight mask in UV space as an approximation of the matcap.
    name = mat.m_Name
    highlight = "pupil" in name.lower() and "highlight" in name.lower()
    if not diffuse and highlight and "_MatCapTex" in slots:
        diffuse = "_MatCapTex"
    ref, env = slots.get(diffuse, (None, None))
    color_keys = ("_MainColor", "_BaseColor") if diffuse == "_MainTex" else ("_BaseColor", "_MainColor")
    tint = next((colors[k] for k in (*color_keys, "_Color", "_TintColor") if k in colors), None)
    color = "#ffffff" if tint is None else "#" + "".join(
        f"{round(_unit(c) * 255):02x}" for c in (tint.r, tint.g, tint.b)
    )

    # _Cutoff is also present on many opaque materials. Only apply it if
    # the shader is actually configured for alpha clipping.
    cutout = (
        queue == 2450
        or bool(keywords & {"_ALPHATEST_ON", "CUTOFF", "ALPHA_TEST"})
        or floats.get("_AlphaClip", 0) > 0
        or floats.get("_UseAlphaTest", 0) > 0
    )
    transparent = (
        highlight
        or queue > 2500
        or bool(keywords & {"TRANSPARENT_MODE", "_ALPHABLEND_ON", "_ALPHAPREMULTIPLY_ON"})
        or (queue < 0 and (floats.get("_BlendDst") == 10 or floats.get("_DstBlend") == 10))
    )
    # In opaque shaders (notably eyes01) the tint alpha controls other effects.
    opacity = _unit(tint.a) if tint and transparent else 1.0
    if highlight and not ref:
        opacity = min(opacity, 0.2)
    result = {
        "pupilHighlight": highlight and diffuse == "_MatCapTex",
        "name": name,
        "texture": ref,
        "color": color,
        "alphaTest": _unit(floats.get("_Cutoff", 0.5)) if cutout else 0.0,
        "transparent": transparent,
        "opacity": opacity,
        "queue": queue,
        "doubleSided": floats.get("_CullMode", floats.get("_Cull", 2)) == 0,
        "scale": [env.m_Scale.x, env.m_Scale.y] if env else [1, 1],
        "offset": [env.m_Offset.x, env.m_Offset.y] if env else [0, 0],
        "maps": [{"slot": key, "texture": value[0]} for key, value in slots.items()],
    }
    # Dorm and chess models use a second UV set for removable expressions.
    # Other variants keep _ExtensionTex populated for unrelated shader effects.
    if "EXTENSION_SECOND_LAYER" in keywords and "_ExtensionTex" in slots:
        texture, layer = slots["_ExtensionTex"]
        scale = [layer.m_Scale.x, layer.m_Scale.y]
        offset = [layer.m_Offset.x, layer.m_Offset.y]
        if "FACE_MODE" in keywords and scale == [1, 1] and offset == [0, 0]:
            # Some dorm prefabs leave selection of their 8×8 mouth atlas to
            # the controller. Use the neutral top-left cell for still views.
            scale, offset = [0.125, 0.125], [0, 0.875]
        result["secondLayer"] = dict(texture=texture, scale=scale, offset=offset)
    return result


def encode(obj, max_size=2048):
    """Return a PNG for native Unity UVs and Three.js TextureLoader (flipY).

    UnityPy already returns a top-down PIL image. Keep the four channels
    independent when scaling packed property maps and opaque albedo textures.
    """
    if obj.type.name != "Texture2D" or max_size < 1:
        raise ValueError("Expected a Texture2D and a positive maximum size")
    texture = obj.read()
    if min(texture.m_Width, texture.m_Height) < 1 or texture.m_Width * texture.m_Height > 8192**2:
        raise ValueError("Invalid or oversized texture")
    image = texture.image
    if image.mode not in ("RGB", "RGBA", "L", "LA"):
        image = image.convert("RGBA")
    factor = max_size / max(image.size)
    if factor < 1:
        size = tuple(max(1, round(d * factor)) for d in image.size)
        bands = [band.resize(size, Image.Resampling.LANCZOS) for band in image.split()]
        image = Image.merge(image.mode, bands)
    result = BytesIO()
    image.save(result, format="PNG", compress_level=2)
    return result.getvalue()
