from parser_jvm_types import parse_signature_arg_str, parse_signature_return_str


def test_parse_signature_arg_str():
    assert parse_signature_arg_str("(Ljava/util/List<Lcom/foo/Bar;>;I)Z") == "Ljava/util/List<Lcom/foo/Bar;>;I"


def test_parse_signature_arg_str_empty_args():
    assert parse_signature_arg_str("()Ljava/util/List<Lcom/foo/Bar;>;") == ""


def test_parse_signature_arg_str_rejects_non_method_signature():
    assert parse_signature_arg_str("Ljava/util/List<Lcom/foo/Bar;>;") is None


def test_parse_signature_arg_str_rejects_unclosed_args():
    assert parse_signature_arg_str("(Ljava/util/List<Lcom/foo/Bar;>;I") is None


def test_parse_signature_return_str():
    assert parse_signature_return_str("(I)Ljava/util/List<Lcom/foo/Bar;>;") == "Ljava/util/List<Lcom/foo/Bar;>;"


def test_parse_signature_return_str_primitive():
    assert parse_signature_return_str("(Ljava/util/List<Lcom/foo/Bar;>;I)Z") == "Z"


def test_parse_signature_return_str_rejects_non_method_signature():
    assert parse_signature_return_str("Ljava/util/List<Lcom/foo/Bar;>;") is None


def test_parse_signature_return_str_rejects_unclosed_args():
    assert parse_signature_return_str("(Ljava/util/List<Lcom/foo/Bar;>;I") is None
