"""The Carve 0.2.1 punctuation contract reaches MkDocs pages."""

from mkdocs_carve.plugin import convert_carve


def test_release_cut_arrows() -> None:
    source = "<=> <==> ---> <--- <---> ===> <=== <===>\n"
    assert "<p>&lt;=&gt; ⇔ ⟶ ⟵ ⟷ ⟹ ⟸ ⟺</p>" in convert_carve(source)
