"""YouTube integration boundary (INT-01 OAuth, PB-02 upload, PB-03 thumbnails.set).

外部送信・認証はこの package の中だけで行う。標準ライブラリだけで実装し、
HTTP は transport.HttpTransport を差し替えて試験する。
"""
