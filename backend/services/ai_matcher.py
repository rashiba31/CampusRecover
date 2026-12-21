"""
AI-Powered Item Matching Engine
================================
Implements 5 coordinated algorithms:
  1. TF-IDF Vectorization (scikit-learn TfidfVectorizer)
  2. Cosine Similarity (scikit-learn cosine_similarity)
  3. RapidFuzz approximate text matching (token_set_ratio / partial_ratio / WRatio)
  4. Visual feature extraction:
       - Primary: TensorFlow Keras MobileNetV2 (ImageNet embeddings, 1280-D) + OpenCV preprocessing
       - Fallback (when TensorFlow is unavailable in the runtime, e.g. Python 3.14):
         Real multi-descriptor CV vector using OpenCV (if installed) or Pillow + NumPy
         (HSV/RGB histograms, 2x2 spatial color grid, Sobel edge/orientation histogram,
          texture variance & aspect ratio) — zero hardcoded scores.
  5. Weighted Similarity Scoring:
       - Text similarity:     35%  (TF-IDF Cosine 55% + RapidFuzz 45%)
       - Image similarity:    35%  (MobileNetV2 or CV feature cosine similarity)
       - Category similarity: 15%
       - Location similarity: 10%
       - Date similarity:      5%

NOTE: AI match scores are strictly advisory and never establish ownership.
"""

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image
from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from extensions import db
from models import FoundItem, ItemMatch, LostItem
from services.notifications import create_notification

# Optional deep-learning / OpenCV imports (detected lazily and honestly reported)
_HAS_CV2 = False
try:
    import cv2  # type: ignore

    _HAS_CV2 = True
except ImportError:
    cv2 = None

_MOBILENET_MODEL = None
_MOBILENET_CHECKED = False
_MOBILENET_AVAILABLE = False

DEFAULT_WEIGHTS = {
    "text": 0.35,
    "image": 0.35,
    "category": 0.15,
    "location": 0.10,
    "date": 0.05,
}

# In-memory feature vector cache keyed by (abs_path, mtime, engine)
_IMAGE_FEATURE_CACHE: Dict[Tuple[str, float, str], np.ndarray] = {}


def _load_mobilenet():
    global _MOBILENET_MODEL, _MOBILENET_CHECKED, _MOBILENET_AVAILABLE
    if _MOBILENET_CHECKED:
        return _MOBILENET_MODEL
    _MOBILENET_CHECKED = True
    try:
        from tensorflow.keras.applications import MobileNetV2  # type: ignore

        _MOBILENET_MODEL = MobileNetV2(
            weights="imagenet", include_top=False, pooling="avg", input_shape=(224, 224, 3)
        )
        _MOBILENET_AVAILABLE = True
    except Exception:
        _MOBILENET_MODEL = None
        _MOBILENET_AVAILABLE = False
    return _MOBILENET_MODEL


def get_active_image_engine() -> str:
    """Return a truthful identifier of the active image feature extraction engine."""
    if _MOBILENET_AVAILABLE or (not _MOBILENET_CHECKED and _is_tensorflow_importable()):
        return "mobilenetv2"
    if _HAS_CV2:
        return "opencv_cv_features"
    return "pillow_cv_features"


def _is_tensorflow_importable() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("tensorflow") is not None
    except Exception:
        return False


def _normalize_text(text: Optional[str]) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _compose_item_text(item) -> str:
    parts = [
        item.item_name or "",
        item.item_name or "",  # boost title term frequency
        item.brand or "",
        item.color or "",
        item.category.name if item.category else "",
        item.description or "",
    ]
    return _normalize_text(" ".join(parts))


def _extract_mobilenet_features(image_path: str) -> Optional[np.ndarray]:
    model = _load_mobilenet()
    if model is None:
        return None
    try:
        from tensorflow.keras.applications.mobilenet_v2 import preprocess_input  # type: ignore

        if _HAS_CV2:
            bgr = cv2.imread(image_path)
            if bgr is None:
                return None
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            resized = cv2.resize(rgb, (224, 224), interpolation=cv2.INTER_AREA)
            arr = resized.astype(np.float32)
        else:
            with Image.open(image_path) as img:
                rgb = img.convert("RGB").resize((224, 224))
                arr = np.asarray(rgb, dtype=np.float32)

        batch = np.expand_dims(arr, axis=0)
        batch = preprocess_input(batch)
        features = model.predict(batch, verbose=0).flatten().astype(np.float32)
        norm = np.linalg.norm(features)
        return features / norm if norm > 1e-8 else features
    except Exception:
        return None


def _extract_cv_features(image_path: str) -> Tuple[Optional[np.ndarray], str]:
    """
    Real computer-vision feature extraction descriptor:
      - HSV color histograms (Hue, Saturation, Value)
      - 2x2 spatial grid mean+std RGB color layout
      - Sobel edge magnitude & orientation histogram (8 bins)
      - Luminance statistics & aspect ratio
    Uses OpenCV when installed, otherwise Pillow + NumPy.
    """
    try:
        if _HAS_CV2:
            bgr = cv2.imread(image_path)
            if bgr is None:
                return None, "none"
            orig_h, orig_w = bgr.shape[:2]
            aspect = float(orig_w) / max(float(orig_h), 1.0)
            rgb = cv2.cvtColor(cv2.resize(bgr, (192, 192)), cv2.COLOR_BGR2RGB)
            hsv = cv2.cvtColor(cv2.resize(bgr, (192, 192)), cv2.COLOR_BGR2HSV)
            gray = cv2.cvtColor(cv2.resize(bgr, (192, 192)), cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0

            h_hist = cv2.calcHist([hsv], [0], None, [18], [0, 180]).flatten()
            s_hist = cv2.calcHist([hsv], [1], None, [12], [0, 256]).flatten()
            v_hist = cv2.calcHist([hsv], [2], None, [12], [0, 256]).flatten()
            gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
            gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
            engine = "opencv_cv_features"
        else:
            with Image.open(image_path) as img:
                orig_w, orig_h = img.size
                aspect = float(orig_w) / max(float(orig_h), 1.0)
                rgb_img = img.convert("RGB").resize((192, 192))
                hsv_img = rgb_img.convert("HSV")
                rgb = np.asarray(rgb_img, dtype=np.float32)
                hsv = np.asarray(hsv_img, dtype=np.float32)
                gray = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]) / 255.0

            h_hist, _ = np.histogram(hsv[:, :, 0], bins=18, range=(0, 256))
            s_hist, _ = np.histogram(hsv[:, :, 1], bins=12, range=(0, 256))
            v_hist, _ = np.histogram(hsv[:, :, 2], bins=12, range=(0, 256))
            gx = np.zeros_like(gray)
            gy = np.zeros_like(gray)
            gx[:, 1:-1] = gray[:, 2:] - gray[:, :-2]
            gy[1:-1, :] = gray[2:, :] - gray[:-2, :]
            engine = "pillow_cv_features"

        # Normalize histograms individually so they represent distributions
        def _l1(v):
            v = v.astype(np.float32)
            s = float(np.sum(v))
            return v / s if s > 1e-8 else v

        color_vec = np.concatenate([_l1(h_hist) * 1.4, _l1(s_hist) * 1.1, _l1(v_hist) * 0.9])

        # 2x2 spatial RGB grid color layout (captures object vs background colors)
        rgb_norm = rgb.astype(np.float32) / 255.0
        grid_feats = []
        mid = rgb_norm.shape[0] // 2
        for r_slice in (slice(0, mid), slice(mid, None)):
            for c_slice in (slice(0, mid), slice(mid, None)):
                patch = rgb_norm[r_slice, c_slice, :]
                grid_feats.extend(np.mean(patch, axis=(0, 1)).tolist())
                grid_feats.extend(np.std(patch, axis=(0, 1)).tolist())
        grid_vec = np.array(grid_feats, dtype=np.float32) * 0.7

        # Gradient magnitude & orientation histogram (shape/texture signature)
        mag = np.sqrt(gx * gx + gy * gy)
        ang = (np.arctan2(gy, gx) + np.pi) % np.pi  # unsigned [0, pi)
        ori_hist, _ = np.histogram(ang, bins=8, range=(0, np.pi), weights=mag)
        mag_hist, _ = np.histogram(mag, bins=8, range=(0, 1.5))
        edge_vec = np.concatenate([_l1(ori_hist) * 1.2, _l1(mag_hist) * 0.8])

        # Luminance & aspect ratio summary
        meta_vec = np.array(
            [
                float(np.mean(gray)),
                float(np.std(gray)),
                min(aspect, 3.0) / 3.0,
            ],
            dtype=np.float32,
        ) * 0.5

        combined = np.concatenate([color_vec, grid_vec, edge_vec, meta_vec]).astype(np.float32)
        norm = np.linalg.norm(combined)
        return (combined / norm if norm > 1e-8 else combined), engine
    except Exception:
        return None, "none"


def extract_image_features(image_path: str) -> Tuple[Optional[np.ndarray], str]:
    if not image_path or not os.path.isfile(image_path):
        return None, "none"

    mtime = os.path.getmtime(image_path)
    # Try MobileNetV2 first when TensorFlow is available
    if _is_tensorflow_importable():
        cache_key = (image_path, mtime, "mobilenetv2")
        if cache_key in _IMAGE_FEATURE_CACHE:
            return _IMAGE_FEATURE_CACHE[cache_key], "mobilenetv2"
        vec = _extract_mobilenet_features(image_path)
        if vec is not None:
            _IMAGE_FEATURE_CACHE[cache_key] = vec
            return vec, "mobilenetv2"

    # Fallback CV descriptor
    engine_key = "opencv_cv_features" if _HAS_CV2 else "pillow_cv_features"
    cache_key = (image_path, mtime, engine_key)
    if cache_key in _IMAGE_FEATURE_CACHE:
        return _IMAGE_FEATURE_CACHE[cache_key], engine_key

    vec, used_engine = _extract_cv_features(image_path)
    if vec is not None:
        _IMAGE_FEATURE_CACHE[(image_path, mtime, used_engine)] = vec
    return vec, used_engine


def compute_image_similarity(
    lost_filename: Optional[str],
    found_filename: Optional[str],
    upload_folder: str,
) -> Tuple[Optional[float], str]:
    if not lost_filename or not found_filename:
        return None, "none"

    lost_path = str(Path(upload_folder) / os.path.basename(lost_filename))
    found_path = str(Path(upload_folder) / os.path.basename(found_filename))

    vec_a, eng_a = extract_image_features(lost_path)
    vec_b, eng_b = extract_image_features(found_path)
    if vec_a is None or vec_b is None or eng_a != eng_b:
        return None, "none"

    raw_cos = float(np.dot(vec_a, vec_b) / (np.linalg.norm(vec_a) * np.linalg.norm(vec_b) + 1e-8))
    if eng_a == "mobilenetv2":
        # Deep embeddings span a wider cosine range; map [0.25, 0.95] smoothly to [0, 100]
        score = max(0.0, min(100.0, ((raw_cos - 0.25) / 0.70) * 100.0))
    else:
        # Color/edge histograms have non-negative baseline correlation; calibrate sharply
        # so matching objects score high while visually distinct objects stay low
        score = max(0.0, min(100.0, ((raw_cos - 0.55) / 0.45) * 100.0))
    return round(score, 2), eng_a


def compute_tfidf_scores(lost_texts: List[str], found_texts: List[str]) -> np.ndarray:
    """
    Fit TF-IDF across all candidate lost & found documents and return
    an (len(lost_texts), len(found_texts)) matrix of cosine similarity scores in [0, 100].
    """
    if not lost_texts or not found_texts:
        return np.zeros((len(lost_texts), len(found_texts)), dtype=np.float32)

    corpus = lost_texts + found_texts
    if not any(doc.strip() for doc in corpus):
        return np.zeros((len(lost_texts), len(found_texts)), dtype=np.float32)

    vectorizer = TfidfVectorizer(
        ngram_range=(1, 2),
        stop_words="english",
        sublinear_tf=True,
        min_df=1,
    )
    matrix = vectorizer.fit_transform(corpus)
    lost_mat = matrix[: len(lost_texts)]
    found_mat = matrix[len(lost_texts) :]
    sim = cosine_similarity(lost_mat, found_mat)
    return np.clip(sim * 100.0, 0.0, 100.0)


def compute_rapidfuzz_score(lost: LostItem, found: FoundItem) -> float:
    name_score = fuzz.token_set_ratio(
        _normalize_text(lost.item_name), _normalize_text(found.item_name)
    )
    desc_score = fuzz.token_set_ratio(
        _normalize_text(lost.description), _normalize_text(found.description)
    )
    brand_score = (
        fuzz.partial_ratio(_normalize_text(lost.brand), _normalize_text(found.brand))
        if (lost.brand and found.brand)
        else 50.0
    )
    color_score = (
        fuzz.token_set_ratio(_normalize_text(lost.color), _normalize_text(found.color))
        if (lost.color and found.color)
        else 50.0
    )
    combined = (
        0.40 * name_score
        + 0.30 * desc_score
        + 0.15 * brand_score
        + 0.15 * color_score
    )
    return round(float(max(0.0, min(100.0, combined))), 2)


def compute_category_similarity(lost: LostItem, found: FoundItem) -> float:
    if lost.category_id == found.category_id:
        return 100.0
    cat_a = _normalize_text(lost.category.name if lost.category else "")
    cat_b = _normalize_text(found.category.name if found.category else "")
    if not cat_a or not cat_b:
        return 0.0
    fuzzy = fuzz.token_set_ratio(cat_a, cat_b)
    return round(fuzzy * 0.5, 2) if fuzzy >= 60 else 0.0


def compute_location_similarity(lost: LostItem, found: FoundItem) -> float:
    loc_a = _normalize_text(lost.location_lost)
    loc_b = _normalize_text(found.location_found)
    if not loc_a or not loc_b:
        return 0.0
    if loc_a == loc_b:
        return 100.0
    token_set = fuzz.token_set_ratio(loc_a, loc_b)
    partial = fuzz.partial_ratio(loc_a, loc_b)
    tokens_a = set(loc_a.split())
    tokens_b = set(loc_b.split())
    jaccard = (len(tokens_a & tokens_b) / len(tokens_a | tokens_b) * 100.0) if (tokens_a | tokens_b) else 0.0
    return round(float(max(token_set * 0.6 + jaccard * 0.4, partial * 0.7)), 2)


def compute_date_similarity(lost: LostItem, found: FoundItem) -> float:
    if not lost.date_lost or not found.date_found:
        return 50.0
    delta = (found.date_found - lost.date_lost).days
    if delta == 0:
        return 100.0
    if 0 < delta <= 1:
        return 95.0
    if 1 < delta <= 3:
        return 85.0
    if 3 < delta <= 7:
        return 70.0
    if 7 < delta <= 14:
        return 50.0
    if 14 < delta <= 30:
        return 30.0
    if delta > 30:
        return 10.0
    # Found slightly before reported lost date (possible date typo)
    if -2 <= delta < 0:
        return 60.0
    if -5 <= delta < -2:
        return 25.0
    return 0.0


def _build_matching_reasons(
    lost: LostItem,
    found: FoundItem,
    tfidf_score: float,
    rf_score: float,
    image_score: Optional[float],
    image_engine: str,
    cat_score: float,
    loc_score: float,
    date_score: float,
) -> List[str]:
    reasons = []
    if cat_score >= 99:
        reasons.append(f"Exact category match: {lost.category.name}")
    elif cat_score > 0:
        reasons.append(f"Related categories ({lost.category.name} / {found.category.name})")

    if lost.brand and found.brand and fuzz.partial_ratio(_normalize_text(lost.brand), _normalize_text(found.brand)) >= 80:
        reasons.append(f"Matching brand: {found.brand}")

    if lost.color and found.color and fuzz.token_set_ratio(_normalize_text(lost.color), _normalize_text(found.color)) >= 80:
        reasons.append(f"Matching colour: {found.color}")

    # Shared meaningful keywords
    stop = {"the", "and", "with", "for", "from", "that", "this", "near", "black", "white", "blue", "red", "small", "large"}
    words_a = {w for w in _compose_item_text(lost).split() if len(w) > 2 and w not in stop}
    words_b = {w for w in _compose_item_text(found).split() if len(w) > 2 and w not in stop}
    shared = sorted(words_a & words_b)[:5]
    if shared:
        reasons.append(f"Shared keywords: {', '.join(shared)}")

    if tfidf_score >= 45:
        reasons.append(f"Strong TF-IDF semantic similarity ({tfidf_score:.0f}%)")
    if rf_score >= 65:
        reasons.append(f"High fuzzy text similarity ({rf_score:.0f}%)")

    if image_score is not None:
        engine_label = (
            "MobileNetV2"
            if image_engine == "mobilenetv2"
            else "OpenCV visual descriptors"
            if image_engine == "opencv_cv_features"
            else "CV color/edge descriptors"
        )
        if image_score >= 70:
            reasons.append(f"Strong visual match via {engine_label} ({image_score:.0f}%)")
        elif image_score >= 45:
            reasons.append(f"Moderate visual similarity via {engine_label} ({image_score:.0f}%)")
    else:
        reasons.append("One or both photos missing — weighted across text, category, location & date")

    if loc_score >= 70:
        reasons.append(f"Close campus location ({lost.location_lost} ↔ {found.location_found})")
    elif loc_score >= 40:
        reasons.append(f"Nearby campus area ({found.location_found})")

    if lost.date_lost and found.date_found:
        delta = (found.date_found - lost.date_lost).days
        if delta == 0:
            reasons.append("Found on the exact same day it was reported lost")
        elif 0 < delta <= 3:
            reasons.append(f"Found {delta} day(s) after being reported lost")
        elif 3 < delta <= 14:
            reasons.append(f"Found within {delta} days of the lost date")

    if not reasons:
        reasons.append("Low baseline overlap across item metadata")
    return reasons


def score_pair(
    lost: LostItem,
    found: FoundItem,
    tfidf_score: float,
    upload_folder: str,
    weights: Optional[Dict[str, float]] = None,
) -> Dict:
    w = weights or DEFAULT_WEIGHTS
    rf_score = compute_rapidfuzz_score(lost, found)
    text_score = round(0.55 * float(tfidf_score) + 0.45 * float(rf_score), 2)

    img_score_opt, img_engine = compute_image_similarity(
        lost.image_filename, found.image_filename, upload_folder
    )
    cat_score = compute_category_similarity(lost, found)
    loc_score = compute_location_similarity(lost, found)
    date_score = compute_date_similarity(lost, found)

    if img_score_opt is not None:
        # Exact specified weights: 35 / 35 / 15 / 10 / 5
        overall = (
            w["text"] * text_score
            + w["image"] * img_score_opt
            + w["category"] * cat_score
            + w["location"] * loc_score
            + w["date"] * date_score
        )
        stored_image_score = img_score_opt
    else:
        # Re-normalize remaining active weights transparently when photo is absent
        non_img_total = w["text"] + w["category"] + w["location"] + w["date"]
        overall = (
            (w["text"] / non_img_total) * text_score
            + (w["category"] / non_img_total) * cat_score
            + (w["location"] / non_img_total) * loc_score
            + (w["date"] / non_img_total) * date_score
        )
        stored_image_score = 0.0

    overall = round(float(max(0.0, min(100.0, overall))), 2)
    reasons = _build_matching_reasons(
        lost, found, tfidf_score, rf_score, img_score_opt, img_engine, cat_score, loc_score, date_score
    )

    return {
        "lost_item_id": lost.id,
        "found_item_id": found.id,
        "text_similarity": text_score,
        "tfidf_cosine_score": round(float(tfidf_score), 2),
        "rapidfuzz_score": rf_score,
        "image_similarity": stored_image_score,
        "category_similarity": cat_score,
        "location_similarity": loc_score,
        "date_similarity": date_score,
        "overall_score": overall,
        "image_engine": img_engine,
        "matching_reasons": reasons,
    }


def run_matching_engine(
    upload_folder: str,
    lost_item_id: Optional[int] = None,
    found_item_id: Optional[int] = None,
    threshold: float = 28.0,
    weights: Optional[Dict[str, float]] = None,
    notify: bool = True,
) -> List[ItemMatch]:
    """
    Execute the full AI matching pipeline across open lost & found items.
    Upserts ItemMatch records for candidates >= threshold, updates statuses
    from 'Reported' -> 'Potential Match' (never declaring ownership), and
    optionally creates in-app notifications for newly discovered strong matches.
    """
    active_statuses = ("Reported", "Potential Match", "Claim Submitted", "Under Verification")

    all_lost = LostItem.query.filter(LostItem.status.in_(active_statuses)).all()
    all_found = FoundItem.query.filter(FoundItem.status.in_(active_statuses)).all()

    if lost_item_id is not None:
        target_lost = [x for x in all_lost if x.id == lost_item_id]
        if not target_lost:
            single = db.session.get(LostItem, lost_item_id)
            target_lost = [single] if single else []
    else:
        target_lost = all_lost

    if found_item_id is not None:
        target_found = [x for x in all_found if x.id == found_item_id]
        if not target_found:
            single = db.session.get(FoundItem, found_item_id)
            target_found = [single] if single else []
    else:
        target_found = all_found

    if not target_lost or not target_found:
        return []

    # Build TF-IDF matrix across the full pool for richer IDF weights
    corpus_lost = list({x.id: x for x in (all_lost + target_lost)}.values())
    corpus_found = list({x.id: x for x in (all_found + target_found)}.values())
    lost_idx = {x.id: i for i, x in enumerate(corpus_lost)}
    found_idx = {x.id: i for i, x in enumerate(corpus_found)}

    tfidf_matrix = compute_tfidf_scores(
        [_compose_item_text(x) for x in corpus_lost],
        [_compose_item_text(x) for x in corpus_found],
    )

    saved_matches: List[ItemMatch] = []

    for lost in target_lost:
        for found in target_found:
            # Skip same reporter matching their own report? No, faculty could report both; keep allowed.
            tfidf_score = float(tfidf_matrix[lost_idx[lost.id], found_idx[found.id]])
            result = score_pair(lost, found, tfidf_score, upload_folder, weights=weights)

            existing = ItemMatch.query.filter_by(
                lost_item_id=lost.id, found_item_id=found.id
            ).first()

            if result["overall_score"] >= threshold:
                is_new = existing is None
                if existing:
                    existing.text_similarity = result["text_similarity"]
                    existing.tfidf_cosine_score = result["tfidf_cosine_score"]
                    existing.rapidfuzz_score = result["rapidfuzz_score"]
                    existing.image_similarity = result["image_similarity"]
                    existing.category_similarity = result["category_similarity"]
                    existing.location_similarity = result["location_similarity"]
                    existing.date_similarity = result["date_similarity"]
                    existing.overall_score = result["overall_score"]
                    existing.image_engine = result["image_engine"]
                    existing.matching_reasons = json.dumps(result["matching_reasons"])
                    match_obj = existing
                else:
                    match_obj = ItemMatch(
                        lost_item_id=lost.id,
                        found_item_id=found.id,
                        text_similarity=result["text_similarity"],
                        tfidf_cosine_score=result["tfidf_cosine_score"],
                        rapidfuzz_score=result["rapidfuzz_score"],
                        image_similarity=result["image_similarity"],
                        category_similarity=result["category_similarity"],
                        location_similarity=result["location_similarity"],
                        date_similarity=result["date_similarity"],
                        overall_score=result["overall_score"],
                        image_engine=result["image_engine"],
                        matching_reasons=json.dumps(result["matching_reasons"]),
                        status="Suggested",
                    )
                    db.session.add(match_obj)

                # Advisory status progression (never declares ownership)
                if lost.status == "Reported":
                    lost.status = "Potential Match"
                if found.status == "Reported":
                    found.status = "Potential Match"

                db.session.flush()
                saved_matches.append(match_obj)

                if notify and is_new and result["overall_score"] >= 45.0:
                    create_notification(
                        user_id=lost.user_id,
                        title=f"Potential match found ({result['overall_score']:.0f}%)",
                        message=(
                            f"Our AI engine identified a potential match for your lost item "
                            f"'{lost.item_name}': '{found.item_name}' found near {found.location_found}. "
                            f"Review the match details and submit a claim if it belongs to you."
                        ),
                        notif_type="match",
                        related_entity_type="match",
                        related_entity_id=match_obj.id,
                    )
                    create_notification(
                        user_id=found.user_id,
                        title=f"Possible owner match ({result['overall_score']:.0f}%)",
                        message=(
                            f"A lost item report ('{lost.item_name}') potentially matches the item "
                            f"you reported found ('{found.item_name}'). No action is required until an admin reviews a claim."
                        ),
                        notif_type="match",
                        related_entity_type="match",
                        related_entity_id=match_obj.id,
                    )

    db.session.commit()
    saved_matches.sort(key=lambda m: m.overall_score, reverse=True)
    return saved_matches
