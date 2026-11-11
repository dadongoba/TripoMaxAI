"""
Model importer for Tripo3D 3dsMax Bridge.

Uses pymxs.runtime for all 3ds Max operations.
Supports: FBX, OBJ (+ MTL), STL, ZIP archives.
Note: GLB/GLTF is NOT supported — 3ds Max has no reliable built-in glTF importer.
Compatible with 3ds Max 2022+ (pymxs API).
"""

import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Optional, Callable

from ..utils.logger import logger
from .status_manager import status

try:
    import pymxs
    rt = pymxs.runtime
    _HAS_PYMXS = True
except ImportError:
    rt = None
    _HAS_PYMXS = False
    logger.warning("pymxs not available — running outside 3ds Max")


# ---------------------------------------------------------------------------
# Public constants
# ---------------------------------------------------------------------------

SUPPORTED_FORMATS = {"obj", "fbx", "stl", "zip"}


# ---------------------------------------------------------------------------
# Helper: get 3ds Max temp directory
# ---------------------------------------------------------------------------

# pymxs (rt) is NOT thread-safe: it may only be called on the 3ds Max main
# thread. The WebSocket server resolves the cache directory from its own daemon
# thread while finalizing a transfer, so calling rt.getDir() there fails and
# silently falls back to the OS temp dir — making transfers ignore the user's
# configured directory. Resolve these Max dirs once (register()/panel startup
# runs on the main thread and primes the cache before any transfer) and reuse
# the cached value from every thread. These dirs are fixed for the session.
_max_temp_dir_cache: Optional[Path] = None
_plugcfg_dir_cache: Optional[Path] = None


def _max_temp_dir() -> Path:
    global _max_temp_dir_cache
    if _max_temp_dir_cache is not None:
        return _max_temp_dir_cache
    try:
        _max_temp_dir_cache = Path(rt.getDir(rt.name("temp")))
    except Exception:
        _max_temp_dir_cache = Path(tempfile.gettempdir())
    return _max_temp_dir_cache


# ---------------------------------------------------------------------------
# Cache directory (user-configurable, persisted across sessions)
# ---------------------------------------------------------------------------

# 3ds Max has no optionVar equivalent to Maya's, so the user-chosen cache
# directory is persisted in a small JSON file under the Max plugin-config dir.
_CACHE_CONFIG_KEY = "cache_dir"
# Subfolder always appended under the user-chosen directory, so transfers never
# land loosely in e.g. the user's Downloads root.
_CACHE_SUBDIR = "tripo_3dsmax_models"


def _plugcfg_dir() -> Path:
    """Return (and memoize) the Max plugin-config directory. See the thread
    -safety note above _max_temp_dir — resolved once on the main thread."""
    global _plugcfg_dir_cache
    if _plugcfg_dir_cache is not None:
        return _plugcfg_dir_cache
    try:
        _plugcfg_dir_cache = Path(rt.getDir(rt.name("plugcfg")))
    except Exception:
        _plugcfg_dir_cache = _max_temp_dir()
    return _plugcfg_dir_cache


def prime_dir_cache() -> None:
    """Resolve the pymxs-backed Max directories on the main thread.

    Called from register() (main thread) so the background WebSocket thread
    never has to touch pymxs to locate the config / temp directories.
    """
    _max_temp_dir()
    _plugcfg_dir()


def _config_file() -> Path:
    """Return the JSON config file path used to persist bridge settings."""
    return _plugcfg_dir() / "tripo3d_3dsmax_bridge.json"


def _read_config() -> dict:
    try:
        cfg_path = _config_file()
        if cfg_path.is_file():
            return json.loads(cfg_path.read_text(encoding="utf-8")) or {}
    except Exception as e:
        logger.warning(f"Failed to read bridge config: {e}")
    return {}


def _write_config(cfg: dict) -> bool:
    try:
        cfg_path = _config_file()
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception as e:
        logger.warning(f"Failed to write bridge config: {e}")
        return False


def _default_cache_dir() -> Path:
    """Fallback cache directory when the user has not configured one."""
    return _max_temp_dir() / "tripo3d_3dsmax"


def get_cache_dir() -> Path:
    """Return the cache directory for bridge transfers.

    Priority:
      1. User-configured directory persisted in the JSON config file.
      2. Fallback to the default temp-based directory (backward compatible).
    """
    configured = ""
    try:
        configured = _read_config().get(_CACHE_CONFIG_KEY, "") or ""
    except Exception:
        configured = ""

    if configured:
        return Path(configured)
    return _default_cache_dir()


def set_cache_dir(path) -> bool:
    """Persist *path* as the cache directory in the JSON config file.

    Returns True on success. Rejects paths that cannot be created or are
    not writable, leaving the previous setting untouched.
    """
    try:
        p = Path(path)
        # Always keep transfers inside a dedicated subfolder so they never land
        # loosely in the user's chosen root (e.g. Downloads). Avoid nesting it
        # twice when the user re-picks an already-configured path.
        if p.name != _CACHE_SUBDIR:
            p = p / _CACHE_SUBDIR
        # 3ds Max's FBX importer (C++ FBX SDK) fails to unpack embedded textures
        # (the <model>.fbm sidecar) under non-ASCII paths, silently dropping
        # texture maps. Reject non-ASCII cache dirs so imports stay correct.
        if not str(p).isascii():
            logger.warning(f"Cache dir must be ASCII-only (FBX textures break otherwise): {p}")
            return False
        p.mkdir(parents=True, exist_ok=True)
        if not os.access(str(p), os.W_OK):
            logger.warning(f"Cache dir not writable: {p}")
            return False
    except Exception as e:
        logger.warning(f"Failed to set cache dir '{path}': {e}")
        return False

    cfg = _read_config()
    cfg[_CACHE_CONFIG_KEY] = str(p)
    if _write_config(cfg):
        logger.info(f"Cache dir set: {p}")
        return True
    return False


def clear_cache() -> int:
    """Delete all per-transfer subdirectories under the cache root.

    Keeps the cache root itself. Returns the number of subdirectories removed.
    Does NOT touch loose files in the root, to minimize accidental deletion.
    """
    root = get_cache_dir()
    removed = 0
    try:
        if not root.is_dir():
            return 0
        for entry in root.iterdir():
            if entry.is_dir():
                # ignore_errors=False so failures raise and are counted honestly;
                # a dir held open by Max would otherwise inflate the count.
                try:
                    shutil.rmtree(str(entry), ignore_errors=False)
                    removed += 1
                except Exception as e:
                    logger.warning(f"Failed to remove cache subdir {entry.name}: {e}")
    except Exception as e:
        logger.warning(f"Cache clear error: {e}")
    logger.info(f"Cache cleared: {removed} subdirectory(ies) removed from {root}")
    return removed


def ensure_cache_dir() -> Path:
    """Return (and create) the cache directory for all bridge transfers."""
    cache_dir = get_cache_dir()
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


# ---------------------------------------------------------------------------
# FBX import options
# ---------------------------------------------------------------------------

def _configure_fbx_import():
    """Apply sane defaults for the FBX importer (Max 2022+)."""
    try:
        rt.FBXImporterSetParam(rt.name("Mode"), rt.name("merge"))
        rt.FBXImporterSetParam(rt.name("Animation"), True)
        rt.FBXImporterSetParam(rt.name("Cameras"), False)
        rt.FBXImporterSetParam(rt.name("Lights"), False)
        rt.FBXImporterSetParam(rt.name("ConvertUnit"), rt.name("cm"))
    except Exception as e:
        logger.warning(f"FBX param config warning: {e}")


# ---------------------------------------------------------------------------
# Core importer
# ---------------------------------------------------------------------------

class ModelImporter:
    """
    Handles importing of 3D model files into the active 3ds Max scene.
    All methods are classmethods — no instance state required.
    """

    @classmethod
    def import_model(
        cls,
        file_path: str,
        file_format: str,
        on_complete: Optional[Callable[[bool, str], None]] = None,
    ):
        """
        Import a model file into the current 3ds Max scene.

        Parameters
        ----------
        file_path : str
            Absolute path to the model file (or ZIP archive).
        file_format : str
            Format hint: 'fbx', 'obj', 'stl', 'zip'. GLB/GLTF is not supported.
        on_complete : callable, optional
            Called with (success: bool, message: str) when done.
        """
        file_path = Path(file_path)
        fmt = file_format.lower().lstrip(".")

        try:
            if not file_path.exists():
                raise FileNotFoundError(f"File not found: {file_path}")

            # --- ZIP: extract and find model file ---
            if fmt == "zip" or file_path.suffix.lower() == ".zip":
                status.set_progress(0.82, "extracting")
                status.set_log(f"Extracting: {file_path.name}")
                file_path, _ = cls._extract_zip(file_path)
                fmt = file_path.suffix.lstrip(".").lower()
                logger.info(f"Extracted model: {file_path}")

            status.set_progress(0.88, "importing")
            status.set_log(f"Importing: {file_path.name}")

            cls._do_import(file_path, fmt)

            status.set_progress(1.0, "done")
            status.set_log(f"Import complete: {file_path.name}")
            logger.info(f"Import complete: {file_path}")

            if on_complete:
                on_complete(True, f"Imported successfully: {file_path.name}")

        except Exception as e:
            msg = f"Import failed [{fmt}]: {e}"
            logger.error(msg)
            status.set_log(msg[:120])
            status.set_progress(0.0, "")
            if on_complete:
                on_complete(False, str(e))
        # NOTE: Do NOT delete the cache dir here.
        # When 3ds Max imports an FBX it extracts embedded textures into a
        # "<model>.fbm/" folder next to the FBX file.  Deleting the cache dir
        # immediately after import removes those textures while the scene still
        # references them, causing the model to appear as a white mesh.
        # There is no automatic reclamation: cached <file_id> directories are
        # only removed when the user clicks "Clean cache" in the panel.

    @classmethod
    def _extract_zip(cls, zip_path: Path):
        """
        Extract a ZIP archive and return (model_file_path, extract_dir).
        Priority: fbx > obj > stl
        """
        extract_dir = zip_path.parent / zip_path.stem
        extract_dir.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(str(zip_path), "r") as zf:
            zf.extractall(str(extract_dir))

        for ext in ("fbx", "obj", "stl"):
            candidates = sorted(extract_dir.rglob(f"*.{ext}"))
            if candidates:
                return candidates[0], extract_dir

        # Give a clear error if the ZIP only contained GLB/GLTF
        glb_found = list(extract_dir.rglob("*.glb")) + list(extract_dir.rglob("*.gltf"))
        if glb_found:
            raise ValueError(
                "GLB/GLTF format is not supported by this 3ds Max bridge. "
                "Please export as FBX or OBJ and try again."
            )

        raise ValueError(f"No supported model file found in ZIP: {zip_path.name}")

    @classmethod
    def _do_import(cls, file_path: Path, fmt: str):
        """
        Call the appropriate 3ds Max importer for the given format.
        Falls back to generic importFile for unknown plugins.
        After import, auto-assigns PBR textures (normal/roughness/metallic)
        that the built-in importers miss.
        """
        if not _HAS_PYMXS:
            raise RuntimeError("pymxs is not available — cannot import into 3ds Max")

        path_str = str(file_path)

        if fmt in ("glb", "gltf"):
            raise RuntimeError(
                "GLB/GLTF format is not supported by this 3ds Max bridge. "
                "Please export as FBX or OBJ and try again."
            )

        # Snapshot existing node handles so we can isolate newly imported nodes
        try:
            existing_handles = {rt.getHandleByAnim(n) for n in rt.objects}
        except Exception:
            existing_handles = set()

        if fmt == "obj":
            cls._import_obj(path_str)
        elif fmt == "fbx":
            cls._import_fbx(path_str)
        elif fmt == "stl":
            cls._import_stl(path_str)
        else:
            logger.warning(f"Unknown format '{fmt}', attempting generic import")
            rt.importFile(path_str, rt.name("noPrompt"))

        # Find newly added nodes and apply any missing PBR textures
        try:
            new_nodes = [
                n for n in rt.objects
                if rt.getHandleByAnim(n) not in existing_handles
            ]
            logger.info(f"Newly imported nodes: {len(new_nodes)}")
            cls._apply_pbr_textures(file_path, new_nodes)
        except Exception as e:
            logger.warning(f"PBR texture auto-assign skipped: {e}")

    @classmethod
    def _import_obj(cls, path_str: str):
        """OBJ import — 3ds Max auto-loads the same-name .mtl file."""
        try:
            # Prefer ObjImp (available in all Max versions)
            rt.importFile(path_str, rt.name("noPrompt"), using=rt.ObjImp)
        except AttributeError:
            rt.importFile(path_str, rt.name("noPrompt"))
        logger.info(f"OBJ imported: {path_str}")

    @classmethod
    def _import_fbx(cls, path_str: str):
        """FBX import with preset options."""
        _configure_fbx_import()
        try:
            rt.importFile(path_str, rt.name("noPrompt"), using=rt.FBXIMP)
        except AttributeError:
            rt.importFile(path_str, rt.name("noPrompt"))
        logger.info(f"FBX imported: {path_str}")

    @classmethod
    def _import_stl(cls, path_str: str):
        """STL import."""
        try:
            rt.importFile(path_str, rt.name("noPrompt"), using=rt.STLImp)
        except AttributeError:
            rt.importFile(path_str, rt.name("noPrompt"))
        logger.info(f"STL imported: {path_str}")

    # ------------------------------------------------------------------
    # PBR texture auto-assignment (post-import)
    # ------------------------------------------------------------------

    # Image file extensions to scan
    _IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tga", ".bmp", ".tiff", ".tif", ".exr"}

    # Keywords for each PBR channel (checked against lowercase filename)
    _TEX_KEYWORDS = {
        "normal":    ["normal", "nrm", "nor", "_n_", "_n."],
        "roughness": ["rough", "roughness"],
        "metallic":  ["metal", "metallic", "metalness"],
        "ao":        ["ao", "ambient_occlusion", "occlusion", "_occ"],
        "basecolor": ["basecolor", "base_color", "diffuse", "albedo", "color", "_d."],
    }

    @classmethod
    def _classify_textures(cls, tex_dirs) -> dict:
        """
        Scan one or more directories for PBR texture files.
        Returns a dict: channel -> Path (or None).
        """
        result = {ch: None for ch in cls._TEX_KEYWORDS}

        if isinstance(tex_dirs, Path):
            tex_dirs = [tex_dirs]

        for tex_dir in tex_dirs:
            if not tex_dir.is_dir():
                continue
            for f in tex_dir.iterdir():
                if f.suffix.lower() not in cls._IMAGE_EXTS:
                    continue
                name_lower = f.name.lower()
                for channel, keywords in cls._TEX_KEYWORDS.items():
                    if result[channel] is not None:
                        continue  # already found
                    if any(kw in name_lower for kw in keywords):
                        result[channel] = f
                        break

        return result

    @classmethod
    def _make_bitmap(cls, path: Path):
        """Create a 3ds Max Bitmaptexture node pointing to *path*."""
        bm = rt.Bitmaptexture()
        bm.filename = str(path)
        return bm

    @classmethod
    def _patch_material_pbr(cls, mat, textures: dict):
        """
        Recursively walk *mat* and assign missing PBR texture channels.
        Handles Multi/Sub-Object (including Standard sub-material conversion)
        and PhysicalMaterial.
        """
        if mat is None:
            return
        try:
            mat_class = str(rt.classOf(mat))

            if mat_class == "Multimaterial":
                for i in range(1, rt.getNumSubMtls(mat) + 1):
                    sub = rt.getSubMtl(mat, i)
                    if sub is None:
                        continue
                    sub_class = str(rt.classOf(sub))
                    if sub_class == "StandardMaterial":
                        # Convert Standard sub-material → PhysicalMaterial
                        try:
                            phys = rt.PhysicalMaterial()
                            phys.name = sub.name
                            diff_map = getattr(sub, "diffuseMap", None)
                            if diff_map is not None:
                                phys.base_color_map = diff_map
                                phys.base_color_map_on = True
                            elif textures.get("basecolor"):
                                phys.base_color_map = cls._make_bitmap(textures["basecolor"])
                                phys.base_color_map_on = True
                            rt.setSubMtl(mat, i, phys)
                            sub = phys
                            logger.info(f"  Converted Standard sub-mtl[{i}] → PhysicalMaterial")
                        except Exception as e:
                            logger.warning(f"  Sub-mtl[{i}] conversion failed: {e}")
                            continue
                    cls._patch_material_pbr(sub, textures)
                return

            if mat_class != "PhysicalMaterial":
                logger.debug(f"Skipping non-PhysicalMaterial: {mat_class}")
                return

            # --- Normal map via Normal_Bump node ---
            if textures.get("normal") and not getattr(mat, "bump_map", None):
                try:
                    nb = rt.Normal_Bump()
                    nb.normal_map = cls._make_bitmap(textures["normal"])
                    nb.flip_green = False
                    mat.bump_map = nb
                    mat.bump_map_on = True
                    mat.bump_map_amt = 1.0
                    logger.info(f"  Applied normal map : {textures['normal'].name}")
                except Exception as e:
                    logger.warning(f"  Normal map assign failed: {e}")

            # --- Roughness map ---
            if textures.get("roughness") and not getattr(mat, "roughness_map", None):
                try:
                    mat.roughness_map = cls._make_bitmap(textures["roughness"])
                    mat.roughness_map_on = True
                    mat.roughness = 1.0
                    logger.info(f"  Applied roughness  : {textures['roughness'].name}")
                except Exception as e:
                    logger.warning(f"  Roughness map assign failed: {e}")

            # --- Metallic / Metalness map ---
            if textures.get("metallic") and not getattr(mat, "metalness_map", None):
                try:
                    mat.metalness_map = cls._make_bitmap(textures["metallic"])
                    mat.metalness_map_on = True
                    mat.metalness = 1.0
                    logger.info(f"  Applied metallic   : {textures['metallic'].name}")
                except Exception as e:
                    logger.warning(f"  Metallic map assign failed: {e}")

        except Exception as e:
            logger.warning(f"PBR patch error on material: {e}")

    @classmethod
    def _apply_pbr_textures(cls, file_path: Path, new_nodes):
        """
        After import, find PBR textures next to *file_path* and assign them
        to the materials on *new_nodes*.

        Texture search paths:
          1. Same directory as the model file (OBJ/ZIP case)
          2. <stem>.fbm/ directory next to the file (FBX embedded textures)

        If the material is a Standard material (common with OBJ import), it will
        be converted to a PhysicalMaterial so all PBR channels can be assigned.
        """
        if not _HAS_PYMXS or not new_nodes:
            return

        search_dirs = [
            file_path.parent,
            file_path.parent / (file_path.stem + ".fbm"),
        ]

        textures = cls._classify_textures(search_dirs)
        found = {ch: p for ch, p in textures.items() if p is not None}
        logger.info(f"PBR texture scan result: { {k: v.name for k, v in found.items()} }")

        extra_channels = {ch for ch in ("normal", "roughness", "metallic") if textures.get(ch)}
        if not extra_channels:
            logger.info("No PBR textures (normal/roughness/metallic) found — skipping patch")
            return

        patched = 0
        for node in new_nodes:
            mat = getattr(node, "material", None)
            if mat is None:
                continue

            mat_class = str(rt.classOf(mat))

            # Convert Standard material → PhysicalMaterial to enable PBR slots
            if mat_class == "StandardMaterial":
                try:
                    phys = rt.PhysicalMaterial()
                    phys.name = mat.name

                    # Carry over diffuse/base color map
                    diff_map = getattr(mat, "diffuseMap", None)
                    if diff_map is not None:
                        phys.base_color_map = diff_map
                        phys.base_color_map_on = True
                    else:
                        # Fallback: use scanned basecolor texture
                        if textures.get("basecolor"):
                            phys.base_color_map = cls._make_bitmap(textures["basecolor"])
                            phys.base_color_map_on = True

                    node.material = phys
                    mat = phys
                    logger.info(f"  Converted Standard → PhysicalMaterial on node: {node.name}")
                except Exception as e:
                    logger.warning(f"  Standard→Physical conversion failed for {node.name}: {e}")
                    continue

            cls._patch_material_pbr(mat, textures)
            patched += 1

        logger.info(f"PBR texture patch applied to {patched} node(s)")

    # ------------------------------------------------------------------
    # Material inspection (post-import audit)
    # ------------------------------------------------------------------

    @classmethod
    def audit_missing_textures(cls):
        """
        Log any scene objects whose material textures cannot be found on disk.
        Does not modify the scene — informational only.
        """
        if not _HAS_PYMXS:
            return
        try:
            for node in rt.objects:
                mat = node.material
                if mat is None:
                    continue
                cls._audit_material(node.name, mat)
        except Exception as e:
            logger.warning(f"Texture audit error: {e}")

    @classmethod
    def _audit_material(cls, node_name: str, mat):
        """Recursively audit a material and its sub-materials."""
        try:
            mat_class = str(rt.classOf(mat))

            # Multi/Sub-Object
            if mat_class == "Multimaterial":
                for i in range(1, rt.getNumSubMtls(mat) + 1):
                    sub = rt.getSubMtl(mat, i)
                    if sub:
                        cls._audit_material(node_name, sub)
                return

            # Physical Material (Max 2017+)
            if mat_class == "PhysicalMaterial":
                bm = getattr(mat, "base_color_map", None)
                if bm and hasattr(bm, "filename"):
                    if bm.filename and not Path(bm.filename).exists():
                        logger.warning(f"Missing texture on [{node_name}]: {bm.filename}")
        except Exception as e:
            logger.debug(f"Material audit skipped for {node_name}: {e}")

