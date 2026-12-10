from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import time
import uuid

from fastapi.testclient import TestClient
import numpy as np
import pytest

from app.database import SessionLocal
from app.models.models import ScoringRun
from app.services import matcher, parser, resume_uploads
from app.services.resume_processing import process_resume
from app.services.scoring import build_batch_embedder, build_job_query, score_cv
from main import app


client = TestClient(app)


class FakeTokenizer:
    def encode(self, text, add_special_tokens=False, **_kwargs):
        return text.lower().split()

    def decode(self, tokens, **_kwargs):
        return " ".join(tokens)

    def num_special_tokens_to_add(self, pair=False):
        return 2


class FakeSentenceTransformer:
    def __init__(self):
        self.tokenizer = FakeTokenizer()
        self.max_seq_length = 32
        self.encode_calls: list[list[str]] = []

    def encode(self, texts, normalize_embeddings=True, show_progress_bar=False):
        self.encode_calls.append(list(texts))
        vectors = []
        for text in texts:
            vec = np.zeros(16, dtype=float)
            for token in text.lower().split():
                vec[sum(ord(ch) for ch in token) % 16] += 1.0
            norm = np.linalg.norm(vec)
            if normalize_embeddings and norm > 0:
                vec = vec / norm
            vectors.append(vec)
        return np.asarray(vectors, dtype=float)


POSTING = {
    "title": "Backend Engineer",
    "description": "Build Python FastAPI services with PostgreSQL and Docker.",
    "required_skills": ["Python", "PostgreSQL", "Docker"],
    "min_years_experience": 2,
    "min_education_level": "bachelor",
}
FIELDS = {
    "years_experience": 3.0,
    "education_level": "bachelor",
    "education_in_progress": None,
}
CVS = [
    "Experience\nBuilt Python FastAPI microservices backed by PostgreSQL and Docker.",
    "Experience\nDesigned marketing brochures and managed social media calendars.",
    "Experience\nMaintained PostgreSQL databases and Docker containers for backend APIs.",
]


def test_get_model_uses_local_cache_first_and_reuses_singleton(monkeypatch):
    calls: list[dict] = []
    fake_model = FakeSentenceTransformer()

    def fake_st(name, **kwargs):
        calls.append({"name": name, **kwargs})
        return fake_model

    monkeypatch.setattr(matcher, "_model", None)
    monkeypatch.setattr(matcher, "SentenceTransformer", fake_st)

    first = matcher.get_model()
    second = matcher.get_model()

    assert first is fake_model
    assert second is fake_model
    assert calls == [{"name": matcher.MODEL_NAME, "local_files_only": True, "device": "cpu"}]


def test_get_model_falls_back_to_remote_when_local_cache_missing(monkeypatch):
    calls: list[dict] = []
    fake_model = FakeSentenceTransformer()

    def fake_st(name, **kwargs):
        calls.append({"name": name, **kwargs})
        if kwargs.get("local_files_only"):
            raise OSError("local cache miss")
        return fake_model

    monkeypatch.setattr(matcher, "_model", None)
    monkeypatch.setattr(matcher, "SentenceTransformer", fake_st)

    assert matcher.get_model() is fake_model
    assert calls == [
        {"name": matcher.MODEL_NAME, "local_files_only": True, "device": "cpu"},
        {"name": matcher.MODEL_NAME, "device": "cpu"},
    ]


def test_get_model_passes_configured_embedding_device_and_handles_auto_or_invalid(monkeypatch):
    calls: list[dict] = []
    fake_model = FakeSentenceTransformer()

    def fake_st(name, **kwargs):
        calls.append({"name": name, **kwargs})
        return fake_model

    monkeypatch.setattr(matcher, "_model", None)
    monkeypatch.setattr(matcher, "SentenceTransformer", fake_st)
    monkeypatch.setattr(matcher.settings, "EMBEDDING_DEVICE", "cuda:0")
    assert matcher.get_model() is fake_model
    assert calls[-1] == {"name": matcher.MODEL_NAME, "local_files_only": True, "device": "cuda:0"}

    monkeypatch.setattr(matcher, "_model", None)
    monkeypatch.setattr(matcher.settings, "EMBEDDING_DEVICE", "auto")
    assert matcher.get_model() is fake_model
    assert calls[-1] == {"name": matcher.MODEL_NAME, "local_files_only": True}

    monkeypatch.setattr(matcher, "_model", None)
    monkeypatch.setattr(matcher.settings, "EMBEDDING_DEVICE", "invalid-device")
    with pytest.raises(matcher.ModelLoadError):
        matcher.get_model()


def test_encode_texts_rejects_non_finite_embeddings(monkeypatch):
    class NanModel:
        def encode(self, texts, **_kwargs):
            return np.full((len(texts), 4), np.nan, dtype=float)

    monkeypatch.setattr(matcher, "_model", NanModel())
    with pytest.raises(matcher.ModelInferenceError, match="non-finite"):
        matcher.encode_texts(["hello world"])


def test_get_model_cold_start_is_thread_safe_and_loads_once(monkeypatch):
    load_calls = 0

    def slow_loader():
        nonlocal load_calls
        load_calls += 1
        time.sleep(0.05)
        return FakeSentenceTransformer()

    monkeypatch.setattr(matcher, "_model", None)
    monkeypatch.setattr(matcher, "_load_sentence_transformer", slow_loader)

    workers = 6
    barrier = Barrier(workers)

    def fetch(_):
        barrier.wait(timeout=10)
        return id(matcher.get_model())

    with ThreadPoolExecutor(max_workers=workers) as pool:
        model_ids = list(pool.map(fetch, range(workers)))

    assert load_calls == 1
    assert len(set(model_ids)) == 1


def test_get_model_failure_raises_model_load_error_and_allows_recovery(monkeypatch):
    attempts = 0
    fake_model = FakeSentenceTransformer()

    def flaky_loader():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise RuntimeError("corrupted cache")
        return fake_model

    monkeypatch.setattr(matcher, "_model", None)
    monkeypatch.setattr(matcher, "_load_sentence_transformer", flaky_loader)

    with pytest.raises(matcher.ModelLoadError):
        matcher.get_model()
    assert matcher._model is None

    assert matcher.get_model() is fake_model
    assert attempts == 2


def test_encode_texts_and_score_resume_wrap_inference_failures(monkeypatch):
    class FailingModel:
        def encode(self, *_args, **_kwargs):
            raise RuntimeError("CUDA/CPU OOM")

    monkeypatch.setattr(matcher, "_model", FailingModel())

    with pytest.raises(matcher.ModelInferenceError):
        matcher.encode_texts(["hello"])

    with pytest.raises(matcher.ModelInferenceError):
        matcher.score_resume("job description", "resume text")


def test_batch_embedder_matches_single_scoring_and_encodes_once(monkeypatch):
    fake_model = FakeSentenceTransformer()
    monkeypatch.setattr(matcher, "_model", fake_model)

    single_results = [score_cv(POSTING, text, fields=FIELDS) for text in CVS]
    single_call_count = len(fake_model.encode_calls)
    assert single_call_count == len(CVS)

    fake_model.encode_calls.clear()
    embed, tokenizer, max_tokens = build_batch_embedder(build_job_query(POSTING), CVS)
    batched_results = [
        score_cv(
            POSTING,
            text,
            fields=FIELDS,
            embed=embed,
            tokenizer=tokenizer,
            max_tokens=max_tokens,
        )
        for text in CVS
    ]

    assert len(fake_model.encode_calls) == 1
    assert [r.as_dict() for r in batched_results] == [r.as_dict() for r in single_results]


def test_batch_embedder_matches_single_scoring_with_dated_multi_role_cvs(monkeypatch):
    fake_model = FakeSentenceTransformer()
    monkeypatch.setattr(matcher, "_model", fake_model)

    dated_cvs = [
        (
            "EXPERIENCE\n"
            "Backend Engineer — CloudCo\n"
            "Jan 2023 – Jan 2025\n"
            "- Built Python FastAPI services with PostgreSQL and Docker.\n"
            "Retail Cashier — Market\n"
            "Jan 2018 – Jan 2022\n"
            "- Handled cash register and customer returns.\n"
        ),
        (
            "EXPERIENCE\n"
            "Marketing Coordinator — Studio\n"
            "Jan 2019 – Jan 2024\n"
            "- Designed brochures and social media calendars.\n"
        ),
    ]
    single_results = [score_cv(POSTING, text, fields=FIELDS) for text in dated_cvs]
    assert len(fake_model.encode_calls) == len(dated_cvs)

    fake_model.encode_calls.clear()
    embed, tokenizer, max_tokens = build_batch_embedder(build_job_query(POSTING), dated_cvs)
    batched_results = [
        score_cv(
            POSTING,
            text,
            fields=FIELDS,
            embed=embed,
            tokenizer=tokenizer,
            max_tokens=max_tokens,
        )
        for text in dated_cvs
    ]

    assert len(fake_model.encode_calls) == 1
    assert [r.as_dict() for r in batched_results] == [r.as_dict() for r in single_results]


def test_concurrent_inference_produces_consistent_outputs(monkeypatch):
    import threading

    class ReentryGuardedTokenizer(FakeTokenizer):
        def __init__(self, owner):
            self._owner = owner

        def encode(self, text, add_special_tokens=False, **kwargs):
            with self._owner._probe_lock:
                self._owner._active_calls += 1
                if self._owner._active_calls > 1:
                    self._owner.overlap_detected = True
            try:
                time.sleep(0.005)
                return super().encode(text, add_special_tokens=add_special_tokens, **kwargs)
            finally:
                with self._owner._probe_lock:
                    self._owner._active_calls -= 1

    class ReentryGuardedModel(FakeSentenceTransformer):
        def __init__(self):
            super().__init__()
            self._probe_lock = threading.Lock()
            self._active_calls = 0
            self.overlap_detected = False
            self.tokenizer = ReentryGuardedTokenizer(self)

        def encode(self, texts, normalize_embeddings=True, show_progress_bar=False):
            with self._probe_lock:
                self._active_calls += 1
                if self._active_calls > 1:
                    self.overlap_detected = True
            try:
                time.sleep(0.01)
                return super().encode(
                    texts,
                    normalize_embeddings=normalize_embeddings,
                    show_progress_bar=show_progress_bar,
                )
            finally:
                with self._probe_lock:
                    self._active_calls -= 1

    fake_model = ReentryGuardedModel()
    monkeypatch.setattr(matcher, "_model", fake_model)

    expected = [score_cv(POSTING, text, fields=FIELDS).as_dict() for text in CVS]
    workers = 6
    barrier = Barrier(workers)

    def run_scoring(_idx: int):
        barrier.wait(timeout=10)
        return [score_cv(POSTING, text, fields=FIELDS).as_dict() for text in CVS]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        all_outputs = list(pool.map(run_scoring, range(workers)))

    assert fake_model.overlap_detected is False
    assert all(output == expected for output in all_outputs)
    encoded_sample = matcher.encode_texts(["Python backend service"], normalize_embeddings=True)
    assert encoded_sample.shape == (1, 16)
    assert np.all(np.isfinite(encoded_sample))
    assert np.isclose(np.linalg.norm(encoded_sample[0]), 1.0)


def test_scoring_endpoint_returns_503_and_creates_no_run_on_model_failure(monkeypatch, tmp_path):
    email = f"ml_fail_{uuid.uuid4().hex}@example.com"
    token = client.post(
        "/auth/register",
        json={"email": email, "password": "Test-Password-123!"},
    ).json()["access_token"]
    from tests.org_helpers import provision_owner_organization

    org_id = provision_owner_organization(email)
    headers = {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}
    job = client.post(
        "/jobs/",
        headers=headers,
        json={
            "title": "Backend Engineer",
            "description": "Build Python APIs with PostgreSQL.",
            "required_skills": ["Python", "PostgreSQL"],
            "min_years_experience": 1,
            "min_education_level": "associate",
        },
    ).json()

    queued_ids: list[int] = []
    monkeypatch.setattr(resume_uploads, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr("app.services.resume_processing.UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", queued_ids.append)
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)
    monkeypatch.setattr(parser, "extract_text", lambda _: "Experience\nPython PostgreSQL developer")
    monkeypatch.setattr(parser, "parse_resume", lambda _: {"name": "Sam Candidate", "years_experience": 2})

    upload = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=headers,
        files={"file": ("sam.pdf", b"%PDF-1.4\nSam Candidate", "application/pdf")},
    )
    assert upload.status_code == 202, upload.text
    process_resume(queued_ids[0])

    def fail_load():
        raise RuntimeError("offline model unavailable")

    monkeypatch.setattr(matcher, "_model", None)
    monkeypatch.setattr(matcher, "_load_sentence_transformer", fail_load)

    response = client.post(f"/jobs/{job['id']}/scoring-runs/", headers=headers)
    assert response.status_code == 503, response.text
    assert "temporarily unavailable" in response.json()["detail"].lower()

    with SessionLocal() as db:
        assert db.query(ScoringRun).filter(ScoringRun.job_id == job["id"]).count() == 0


def test_scoring_fields_recompute_present_tenure_and_409_on_concurrent_delete(monkeypatch, tmp_path):
    from datetime import date
    from types import SimpleNamespace
    from redis.exceptions import ConnectionError as RedisConnectionError
    from app.services import scoring_runs

    resume_obj = SimpleNamespace(
        raw_text="Experience\nBackend Developer\nJan 2024 – Present\n",
        parsed_data='{"years_experience": 1.0, "education_level": "bachelor", "education_in_progress": null}',
    )
    fields_2026 = scoring_runs._resume_scoring_fields(resume_obj, date(2026, 1, 1))
    fields_2027 = scoring_runs._resume_scoring_fields(resume_obj, date(2027, 1, 1))
    assert fields_2026["years_experience"] == 2.0
    assert fields_2027["years_experience"] == 3.0

    email = f"ml_conc_{uuid.uuid4().hex}@example.com"
    token = client.post(
        "/auth/register",
        json={"email": email, "password": "Test-Password-123!"},
    ).json()["access_token"]
    from tests.org_helpers import provision_owner_organization

    org_id = provision_owner_organization(email)
    headers = {"Authorization": f"Bearer {token}", "X-Organization-ID": str(org_id)}
    job = client.post(
        "/jobs/",
        headers=headers,
        json={
            "title": "Backend Engineer",
            "description": "Build Python APIs.",
            "required_skills": ["Python"],
            "min_years_experience": 1,
            "min_education_level": "associate",
        },
    ).json()

    queued_ids: list[int] = []
    monkeypatch.setattr(resume_uploads, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr("app.services.resume_processing.UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(resume_uploads, "enqueue_resume_item", queued_ids.append)
    monkeypatch.setattr(resume_uploads, "reserve_resume_uploads", lambda *_: True)
    monkeypatch.setattr(parser, "extract_text", lambda _: "Experience\nPython developer Jan 2024 - Jan 2025")
    monkeypatch.setattr(parser, "parse_resume", lambda _: {"name": "Alex", "years_experience": 1.0})

    upload = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=headers,
        files={"file": ("alex.pdf", b"%PDF-1.4\nAlex", "application/pdf")},
    )
    assert upload.status_code == 202, upload.text
    process_resume(queued_ids[0])

    monkeypatch.setattr(matcher, "_model", FakeSentenceTransformer())
    monkeypatch.setattr(
        scoring_runs,
        "score_cv",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            scoring_runs.ScoringConcurrencyError("deleted concurrently")
        ),
    )
    conflict = client.post(f"/jobs/{job['id']}/scoring-runs/", headers=headers)
    assert conflict.status_code == 409

    # Also verify single strict upload returns 503 if enqueue_resume_item fails with Redis error
    monkeypatch.setattr(
        resume_uploads,
        "enqueue_resume_item",
        lambda _id: (_ for _ in ()).throw(RedisConnectionError("redis unavailable")),
    )
    strict_fail = client.post(
        f"/jobs/{job['id']}/resumes/",
        headers=headers,
        files={"file": ("enqueue_down.pdf", b"%PDF-1.4\nDown", "application/pdf")},
    )
    assert strict_fail.status_code == 503
