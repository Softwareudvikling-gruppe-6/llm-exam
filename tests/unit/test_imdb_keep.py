import gzip

from dataset_collection import collect

FILES = {
    "title.ratings": "tconst\taverageRating\tnumVotes\ntt1\t7.9\t100\n",
    "title.basics": "tconst\n",
    "title.principals": "tconst\n",
    "name.basics": "nconst\n",
}


def test_kept_imdb_data_is_stored_in_the_folder(tmp_path, monkeypatch):
    def download(directory):
        for name, text in FILES.items():
            gzip.open(directory / f"{name}.tsv.gz", "wt", encoding="utf-8").write(text)
        return directory

    monkeypatch.setattr(collect, "download_imdb", download)
    subset = collect.kept_imdb_subset(["tt1"], tmp_path)
    assert subset["ratings"] == {"tt1": {"rating": "7.9", "votes": "100"}}
    assert len(list(tmp_path.glob("imdb-*.json"))) == 1


def test_kept_imdb_data_is_not_downloaded_again(tmp_path, monkeypatch):
    downloads = []
    monkeypatch.setattr(collect, "imdb_subset", lambda tconsts: downloads.append(tconsts) or {"titles": tconsts})
    first = collect.kept_imdb_subset(["tt1"], tmp_path)
    assert collect.kept_imdb_subset(["tt1"], tmp_path) == first
    assert downloads == [["tt1"]]


def test_collecting_films_keeps_the_imdb_data_in_the_given_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(collect, "imdb_subset", lambda tconsts: {"ratings": {}, "basics": {}, "principals": {}, "names": {}})
    assert collect.collect_films([], imdb_keep=tmp_path) == ([], [])
    assert len(list(tmp_path.glob("imdb-*.json"))) == 1
