import os
import pytest

from isoflow.workspace import Workspace


@pytest.fixture(scope="session")
def ws(tmp_path_factory):
    """합성 데이터 생성 + 전체 처리(세션당 한 번, 약 30초)."""
    os.environ["ISOFLOW_AI_MODE"] = "demo"
    w = Workspace(tmp_path_factory.mktemp("ws"))
    w.generate(seed=7)
    w.process_all(log=None)
    return w
