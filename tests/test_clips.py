import gc
import json
import struct
import sys
import unittest
import warnings
from types import SimpleNamespace
from zlib import crc32

import numpy as np

import clips
from inventory import DEFAULT


def frame(time, keys):
    buf = struct.pack("<fI", time, len(keys))
    for key in keys:
        buf += struct.pack("<I4f", *key)
    return list(struct.unpack(f"<{len(buf)//4}I", buf))


def example():
    # Position is cubic, quaternion is sampled, scale is constant. Include an
    # ignored scalar prefix in the last bank to exercise binding alignment.
    sparse = frame(0, [(0, 1, 2, 3, 4), (1, 0, 0, 0, 1), (2, 0, 0, 0, 0)])
    sparse += frame(.5, [(1, 0, 0, 0, -1)])
    sparse += frame(1, [(0, 0, 0, 0, 10)])
    sparse += frame(float("inf"), [])
    data = {
        "m_StreamedClip": {"curveCount": 3, "data": sparse},
        "m_DenseClip": {
            "m_SampleRate": 2, "m_FrameCount": 4, "m_BeginTime": 0, "m_CurveCount": 4,
            "m_SampleArray": [0, 0, 0, 1, 0, 0, 0, -1, 0, 1, 0, 1, 0, 1, 0, 1],
        },
        "m_ConstantClip": {"data": [12, 1, 1, 2]},
    }
    return {
        "m_Name": "Example", "m_SampleRate": 2,
        "m_MuscleClip": {"m_StartTime": 0, "m_StopTime": 1, "m_Clip": {"data": data}},
        "m_ClipBindingConstant": {"genericBindings": [
            {"typeID": kind, "attribute": attr, "path": crc32(b"rig/head")}
            for kind, attr in [(4, 1), (4, 2), (137, 18), (4, 3)]
        ]},
    }


class TestClip(unittest.TestCase):
    def test_banks_and_suffixes(self):
        obj = SimpleNamespace(read_typetree=example)
        self.assertEqual(clips.info(obj), {"name": "Example", "duration": 1.0, "fps": 2.0})
        result = clips.decode(obj, {"Scene/Prefab/rig/head": 5})
        position, rotation, scale = result["tracks"]
        self.assertEqual(position["node"], 5)
        self.assertEqual(position["times"], [0, .5, 1])
        self.assertEqual(position["values"], [4, 1, 0, 6.125, -1, 0, 10, -1, 0])
        self.assertEqual(rotation["property"], "quaternion")
        self.assertEqual(rotation["values"][4:8], [0, 0, 0, 1])
        np.testing.assert_allclose(rotation["values"][-4:], [0, 2**-.5, 0, 2**-.5])
        self.assertEqual(scale["times"], [0])
        self.assertEqual(scale["values"], [1, 1, 2])
        json.dumps(result, allow_nan=False)

    def test_timeline_without_rig(self):
        clip = clips.timeline_clip(SimpleNamespace(read_typetree=example))
        self.assertEqual(clip['tracks'][0]['pathHash'], crc32(b'rig/head'))
        self.assertEqual(clip['tracks'][0]['times'], [0, .5, 1])
        self.assertEqual(clip['curves'], example()['m_MuscleClip']['m_Clip']['data'])
        self.assertEqual(clip['bindings'], example()['m_ClipBindingConstant']['genericBindings'])
        json.dumps(clip, allow_nan=False)

    def test_exact_or_unambiguous_only(self):
        obj = SimpleNamespace(read_typetree=example)
        paths = {"A/rig/head": 1, "B/rig/head": 2}
        self.assertFalse(clips.decode(obj, paths)["tracks"])
        paths["rig/head"] = 0
        self.assertEqual(clips.decode(obj, paths)["tracks"][0]["node"], 0)

    def test_discrete_reference_precedes_dense_and_constant_curves(self):
        clip = example()
        stream = clip["m_MuscleClip"]["m_Clip"]["data"]["m_StreamedClip"]
        stream["discreteCurveCount"] = 1
        stream["data"] = frame(-3e38, [(3, 0, 0, 0, 1)]) + stream["data"]
        clip["m_ClipBindingConstant"]["genericBindings"].insert(
            1, {"typeID": 137, "customType": 21, "isPPtrCurve": 1, "attribute": 0, "path": 0})
        paths = {"rig/head": 5}
        expected = clips.decode(SimpleNamespace(read_typetree=example), paths)
        actual = clips.decode(SimpleNamespace(read_typetree=lambda: clip), paths)
        self.assertEqual(actual, expected)

    def test_euler_static_pose(self):
        data = example()
        data["m_MuscleClip"]["m_StopTime"] = 0
        data["m_MuscleClip"]["m_Clip"]["data"]["m_ConstantClip"]["data"] = [12, 90, 90, 0]
        data["m_ClipBindingConstant"]["genericBindings"][-1]["attribute"] = 4
        result = clips.decode(SimpleNamespace(read_typetree=lambda: data), {"rig/head": 3})
        self.assertEqual(result["duration"], 0)
        self.assertEqual(result["tracks"][-1]["values"], [.5, .5, -.5, .5])


class TestCachedClips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = DEFAULT / "pc" if (DEFAULT / "pc").is_dir() else DEFAULT
        manifest = next(base.glob("assethash_307_334_*.bytes"), None)
        if not manifest:
            raise unittest.SkipTest("PC cache build 334 unavailable")
        rows = json.loads(manifest.read_bytes())["assetHashList"]
        cls.files = {path: base / f"{key}.ys" for path, key, *_ in (row.split("|") for row in rows)}
        cls.assets, cls.paths = cls.load_model("hero", "1084", ui=True)

    @classmethod
    def load_model(cls, category, code, ui=False):
        import UnityPy

        hero = cls.files[f"comchar/assets/comchar/artresources/char/{category}/{code}.ys"]
        prefab = cls.files[f"comchar/char/{code}{'ui' if ui else ''}_tpose.ys"]
        if not hero.exists() or not prefab.exists():
            raise unittest.SkipTest(f"{code} bundles unavailable")

        def load(path):
            raw = path.read_bytes()
            return UnityPy.load(raw[raw.index(b"UnityFS"):])

        version = UnityPy.config.FALLBACK_UNITY_VERSION
        try:
            UnityPy.config.FALLBACK_UNITY_VERSION = "2022.3.21f1"
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="No valid Unity version found.*")
                rig, assets = load(prefab), load(hero)
        finally:
            UnityPy.config.FALLBACK_UNITY_VERSION = version

        transforms = {o.path_id: o.read() for o in rig.objects if o.type.name == "Transform"}

        def relative(node):
            t = transforms[node]
            if not t.m_Father.m_PathID:
                return []
            return relative(t.m_Father.m_PathID) + [t.m_GameObject.read().m_Name]

        return assets, {"/".join(relative(node)): i for i, node in enumerate(transforms)}

    def test_1084_morphs(self):
        mesh = next(o.read() for o in self.assets.objects if o.type.name == "Mesh"
                    and o.peek_name() == "face" and o.container.endswith("/1084ui_tpose.FBX"))
        names = [c.name for c in mesh.m_Shapes.channels]
        obj = next(o for o in self.assets.objects if o.type.name == "AnimationClip"
                   and o.peek_name() == "skill_qte")
        node = self.paths["face"]
        result = clips.decode(obj, self.paths, {node: names})
        morphs = {t["property"]: t for t in result["tracks"] if t["property"].startswith("morph")}
        self.assertEqual(len(morphs), 17)
        self.assertEqual(sum(len(t["times"]) > 1 for t in morphs.values()), 8)
        eye = morphs[f"morphTargetInfluences[{names.index('face_biyan1_L')}]"]
        self.assertEqual(eye["node"], node)
        self.assertEqual(len(eye["values"]), 131)
        self.assertEqual((min(eye["values"]), max(eye["values"])), (0, 1))

    def test_1084_ui_and_combat(self):
        paths = self.paths
        found = set()
        for obj in self.assets.objects:
            if obj.type.name != "AnimationClip" or obj.peek_name() not in ("ui_stand", "pose0", "attack1"):
                continue
            meta = clips.info(obj)
            result = clips.decode(obj, paths)
            tracks = result["tracks"]
            animated = meta["duration"] > 0
            found.add((meta["name"], animated))
            self.assertGreater(len(tracks), 150)
            self.assertEqual(any(len(t["times"]) > 1 for t in tracks), animated)
            for t in tracks:
                width = 4 if t["property"] == "quaternion" else 3
                self.assertEqual(len(t["values"]), len(t["times"]) * width)
                self.assertLessEqual(t["times"][-1], meta["duration"])
            if meta["name"] == "ui_stand" and animated:
                self.assertEqual(len(tracks), 345)
                self.assertEqual(meta["duration"], 2)
                root = next(t for t in tracks if t["node"] == paths["root/Bip001"]
                            and t["property"] == "position")
                self.assertAlmostEqual(root["values"][2], 1.4459051)
                self.assertEqual(len(root["times"]), 61)
        self.assertEqual(found, {("ui_stand", True), ("ui_stand", False), ("pose0", False), ("attack1", True)})


def survey():
    """Reproduce the 26-bundle build 334 sample: python -m tests.test_clips --survey"""
    TestCachedClips.setUpClass()
    total = 0
    for category, codes in {
        "hero": "1001 1022 1035 1045 1055 1070 1084 1127 1211 6055 6080 6108 6134",
        "monster": "2017 2046 2067 2089 2113 2145 3024 3048 4012 4038 5035 5095 6099",
    }.items():
        for code in codes.split():
            assets, paths = TestCachedClips.load_model(category, code)
            count = 0
            for obj in assets.objects:
                if obj.type.name != "AnimationClip":
                    continue
                result = clips.decode(obj, paths)
                tracks = result["tracks"]
                if not tracks or any(b <= a for t in tracks for a, b in zip(t["times"], t["times"][1:])):
                    raise ValueError(f"{category}/{code}: {obj.peek_name()}")
                count += 1
            print(category, code, count)
            total += count
            del assets
            gc.collect()
    print("Decoded with matching tracks and increasing key times:", total)


if __name__ == "__main__":
    if "--survey" in sys.argv:
        survey()
    else:
        unittest.main()
