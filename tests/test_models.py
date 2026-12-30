import numpy as np
import pytest
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace

from assistant.models import E5Embedder, mean_pool


def test_padding_does_not_change_the_vector():
    hidden = np.array([[[3.0, 4.0], [3.0, 4.0]], [[3.0, 4.0], [100.0, -7.0]]])
    vectors = mean_pool(hidden, np.array([[1, 1], [1, 0]]))
    assert vectors.tolist() == [pytest.approx([0.6, 0.8]), pytest.approx([0.6, 0.8])]


def test_tokenizer_pads_and_truncates(tmp_path, settings):
    tokenizer = Tokenizer(WordLevel({"<pad>": 1, "<unk>": 3, "ciao": 4}, unk_token="<unk>"))
    tokenizer.pre_tokenizer = Whitespace()
    embedder = E5Embedder(settings.model_copy(update={"model_folder": tmp_path}))
    path = tmp_path / settings.embedding_model.replace("/", "--") / settings.embedding_revision / "tokenizer.json"
    path.parent.mkdir(parents=True)
    tokenizer.save(str(path))
    short, long = embedder._load_tokenizer().encode_batch(["ciao", "ciao " * 600])
    assert len(short.ids) == len(long.ids) == 512
    assert short.ids[:2] == [4, 1] and sum(short.attention_mask) == 1
