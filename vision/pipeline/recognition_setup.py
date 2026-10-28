"""Shared wiring for the Phase 3 scripts (and, later, the vision worker)."""
from __future__ import annotations

import logging
from dataclasses import dataclass

from vision.config import AppConfig
from vision.face import QualityGate, create_face_detector, create_face_embedder
from vision.face.base import FaceDetector, FaceEmbedder
from vision.identity import IdentityManager
from vision.pipeline.recognition_stage import RecognitionStage
from vision.recognition import Gallery

logger = logging.getLogger(__name__)


@dataclass
class RecognitionComponents:
    detector: FaceDetector
    embedder: FaceEmbedder
    gallery: Gallery
    quality: QualityGate


def load_components(cfg: AppConfig) -> RecognitionComponents:
    detector = create_face_detector(cfg.face)
    detector.load()
    embedder = create_face_embedder(cfg.face)
    embedder.load()
    dim = getattr(embedder, "dim", 128)
    gallery = Gallery.load(cfg.recognition.gallery_dir, embedder.model_name, dim)
    logger.info("GALLERY_LOADED employees=%d dir=%s", len(gallery), cfg.recognition.gallery_dir)
    return RecognitionComponents(detector, embedder, gallery, QualityGate(cfg.quality))


def build_stage(cfg: AppConfig, comps: RecognitionComponents) -> RecognitionStage:
    return RecognitionStage(
        comps.detector, comps.embedder, comps.gallery, IdentityManager(cfg.identity),
        comps.quality, cfg.face, cfg.recognition, cfg.identity)
