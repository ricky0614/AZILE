from pathlib import Path

import pytest
import yaml

from azile.classifier import Classifier
from azile.knowledge import load_keywords
from azile.models import Label

CASES = yaml.safe_load((Path(__file__).parent / "cases" / "classification.yaml").read_text("utf-8"))


@pytest.fixture(scope="module")
def classifier():
    return Classifier(load_keywords())


@pytest.mark.parametrize("case", CASES, ids=[c["text"] for c in CASES])
def test_classification_cases(classifier, case):
    assert classifier.classify(case["text"]).label == Label(case["label"])


def test_priority_criticism_over_empathy(classifier):
    # 「大変」(共感) と「気にしすぎ」(否定) を両方含む場合は否定を優先
    assert classifier.classify("大変だろうけど気にしすぎだよ").label == Label.CRITICISM
