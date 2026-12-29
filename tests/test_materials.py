import io
import json
from types import SimpleNamespace as Record
import unittest
import warnings

from PIL import Image

from inventory import DEFAULT
from materials import describe, encode


def material(slots=(), name="body", queue=2000, keywords=(), colors=(), floats=()):
    props = Record(
        m_TexEnvs=[
            (key, Record(m_Texture=Record(m_PathID=number), m_Scale=Record(x=1, y=1),
                         m_Offset=Record(x=0.25, y=0)))
            for key, number in slots
        ],
        m_Floats=floats, m_Colors=colors
    )
    return Record(read=lambda: Record(m_Name=name, m_SavedProperties=props,
                                     m_ValidKeywords=keywords, m_CustomRenderQueue=queue))


def resolve(ptr):
    return f"bundle/{ptr.m_PathID}" if ptr.m_PathID != 42 else None


class MaterialTests(unittest.TestCase):
    def test_base_map_priority_and_unresolved_references(self):
        mat = material([("_MaskTex", 9), ("_MainTex", 3), ("_BaseMap", -4),
                        ("_Missing", 42), ("_Null", 0)])
        data = describe(mat, resolve)
        self.assertEqual(data["texture"], "bundle/-4")
        self.assertEqual(data["offset"], [0.25, 0])
        self.assertEqual(len(data["maps"]), 3)
        self.assertIsNone(describe(material([("_MaskTex", 9)]), resolve)["texture"])

    def test_opaque_eyes_have_tint_alpha_and_unused_cutoff(self):
        mat = material([("_MainTex", 1)], name="eyes01", queue=2001,
                       colors=[("_MainColor", Record(r=1, g=0.5, b=0, a=0.2))],
                       floats=[("_Cutoff", 0.5)])
        data = describe(mat, resolve)
        self.assertEqual(data["color"], "#ff8000")
        self.assertEqual(data["alphaTest"], 0)
        self.assertFalse(data["transparent"])
        self.assertEqual(data["opacity"], 1)

    def test_second_layer_respects_active_shader_and_authored_atlas_cell(self):
        slots = [("_MainTex", 12), ("_ExtensionTex", -65)]
        inactive = describe(material(slots, keywords=["HAIR_MODE"]), resolve)
        self.assertNotIn("secondLayer", inactive)
        mat = material(slots, keywords=["EXTENSION_SECOND_LAYER"])
        env = dict(mat.read().m_SavedProperties.m_TexEnvs)["_ExtensionTex"]
        env.m_Scale.x = env.m_Scale.y = 0.5
        env.m_Offset.x = 0
        env.m_Offset.y = 0.5
        data = describe(mat, resolve)
        self.assertEqual(data["texture"], "bundle/12")
        self.assertEqual(data["secondLayer"], dict(texture="bundle/-65", scale=[0.5, 0.5],
                                                   offset=[0, 0.5]))
        self.assertFalse(data["transparent"])
        self.assertIn({"slot": "_ExtensionTex", "texture": "bundle/-65"}, data["maps"])

    def test_neutral_chibi_expression_for_unset_mouth_grid(self):
        mat = material([("_MainTex", 1), ("_ExtensionTex", 2)],
                       keywords=["EXTENSION_SECOND_LAYER", "FACE_MODE"])
        env = dict(mat.read().m_SavedProperties.m_TexEnvs)["_ExtensionTex"]
        env.m_Offset.x = 0
        layer = describe(mat, resolve)["secondLayer"]
        self.assertEqual(layer["offset"], [0, 0.875])
        self.assertEqual(layer["scale"], [0.125, 0.125])
        self.assertEqual(env.m_Scale.x, 1)

    def test_local_chibi_faces_in_preview_and_full_model(self):
        import struct
        from inventory import Inventory
        from models import Library
        try:
            inv = Inventory(region="global")
        except FileNotFoundError:
            self.skipTest("Requires a Global PC installation")
        if inv.app_version != 293 or inv.build != 213:
            self.skipTest("Requires Global 293/213")
        lib = Library(inv)
        for logical, texture in [("char/6001", "eyes"), ("char/6084", "mouth"),
                                 ("chardorm/9011", "mouth"), ("chardorm/activity/kali/9156", "mouth")]:
            key = inv.paths.get("comcharq/" + logical + "_tpose.ys")
            if not key:
                self.skipTest(f"Requires {logical}")
            for preview in (True, False):
                with self.subTest(model=logical, preview=preview):
                    binary = lib.model(key, preview)
                    size = struct.unpack_from("<I", binary)[0]
                    data = json.loads(binary[4:4+size])
                    self.assertEqual(data["nodes"][0]["rotation"], [0, 0, 0, 1])
                    self.assertEqual(data["nodes"][0]["position"], [0, 0, 0])
                    part = next(p for p in data["parts"] if p["visible"] and "uv1" in p["attrs"])
                    self.assertEqual(part["attrs"]["uv1"][1], part["vertices"] * 2)
                    self.assertNotEqual(part["attrs"]["uv1"], part["attrs"]["uv"])
                    layer = next(data["materials"][i]["secondLayer"] for i in part["materials"]
                                 if "secondLayer" in data["materials"][i])
                    obj = lib.obj(layer["texture"], "Texture2D")
                    self.assertEqual(obj.peek_name(), texture)
                    self.assertEqual(obj.read().image.getchannel("A").getextrema(), (0, 255))

    def test_transparency_and_cutout_are_independent(self):
        glass = material([("_BaseMap", 1)], queue=3000,
                         colors=[("_BaseColor", Record(r=1, g=1, b=1, a=0.6))])
        self.assertTrue(describe(glass, resolve)["transparent"])
        self.assertEqual(describe(glass, resolve)["opacity"], 0.6)
        cutout = describe(material(keywords=["_ALPHATEST_ON"], floats=[("_Cutoff", 0.4)]), resolve)
        self.assertFalse(cutout["transparent"])
        self.assertEqual(cutout["alphaTest"], 0.4)
        shine = describe(material([("_MatCapTex", 8)], name="Pupil_highlight01"), resolve)
        self.assertTrue(shine["transparent"])
        self.assertEqual(shine["texture"], "bundle/8")

    def test_png_orientation_and_channels(self):
        src = Image.new("RGBA", (16, 8), (225, 0, 0, 0))
        src.paste((0, 0, 210, 0), (0, 4, 16, 8))
        tex = Record(type=Record(name="Texture2D"),
                     read=lambda: Record(image=src, m_Width=16, m_Height=8))
        with Image.open(io.BytesIO(encode(tex))) as result:
            self.assertEqual(result.tobytes(), src.tobytes())
        with Image.open(io.BytesIO(encode(tex, 8))) as result:
            self.assertEqual(result.size, (8, 4))
            self.assertGreater(result.getpixel((0, 0))[0], 200)
            self.assertGreater(result.getpixel((0, 3))[2], 180)

    def test_cached_materials(self):
        """Check both character shader generations and an external weapon texture."""
        pc = DEFAULT / "pc" if (DEFAULT / "pc").is_dir() else DEFAULT
        manifest = next(pc.glob("assethash_307_334_*.bytes"), None)
        if not manifest:
            self.skipTest("Requires PC build 334")
        import UnityPy
        entries = json.loads(manifest.read_bytes())["assetHashList"]
        refs = {p: pc / (h + ".ys") for p, h, *_ in (item.split("|") for item in entries)}
        targets = {"/char/hero/1084.ys": ("hair01", "_MainTex"),
                   "/char/hero/1001.ys": ("body03", "_BaseMap"),
                   "/weapon/108400/model/ui/weapon01.ys": ("weapon01_01", "_MainTex"),
                   "/charq/hero/6096/materials/609600/body01.ys": ("body01", "_MainTex")}
        old_version = UnityPy.config.FALLBACK_UNITY_VERSION
        self.addCleanup(setattr, UnityPy.config, "FALLBACK_UNITY_VERSION", old_version)
        UnityPy.config.FALLBACK_UNITY_VERSION = "2022.3.21f1"
        for suffix, (name, slot) in targets.items():
            path = next((f for k, f in refs.items() if k.endswith(suffix) and f.is_file()), None)
            with self.subTest(suffix=suffix), warnings.catch_warnings():
                if path is None:
                    self.skipTest(f"Bundle unavailable: {suffix}")
                warnings.filterwarnings("ignore", message="No valid Unity version found.*")
                raw = path.read_bytes()
                env = UnityPy.load(raw[raw.index(b"UnityFS"):])
                obj = next(o for o in env.objects if o.type.name == "Material" and o.read().m_Name == name)
                data = describe(obj, resolve)
                ptr = dict(obj.read().m_SavedProperties.m_TexEnvs)[slot].m_Texture
                self.assertIsNotNone(data["texture"])
                self.assertEqual(data["texture"], resolve(ptr))
                if suffix.startswith("/weapon/"):
                    self.assertGreater(ptr.m_FileID, 0)
                    image_path = next(
                        f for k, f in refs.items() if k.endswith("/weapon/108400/model/ui/weapon01_01.ys")
                    )
                    if not image_path.is_file():
                        self.skipTest("External weapon texture unavailable")
                    raw = image_path.read_bytes()
                    external = UnityPy.load(raw[raw.index(b"UnityFS"):])
                    cab = ptr.assetsfile.externals[ptr.m_FileID - 1].path.split("/")[-1]
                    self.assertEqual(next(iter(external.assets)).name, cab)
                    texture = next(o for o in external.objects if o.path_id == ptr.m_PathID)
                else:
                    self.assertEqual(ptr.m_FileID, 0)
                    texture = ptr.deref()
                with Image.open(io.BytesIO(encode(texture, 128))) as result:
                    self.assertLessEqual(max(result.size), 128)
                    result.verify()
