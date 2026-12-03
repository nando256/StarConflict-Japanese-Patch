# StarConflict-Japanese-Patch

Steam版『Star Conflict』用の非公式日本語化パッチ（動的生成インストーラー）です。  
著作権保護のため、ゲーム本体のアセットやバイナリは一切同梱せず、手元のゲームデータから日本語フォント（`data/fonts_japanese.pak`）および日本語文字列辞書（`strings/japanese/string.txt`）を動的に生成・適用します。

## 特長
- **既存言語を維持**: 英語・中国語など他言語のデータや `fonts_chinese.pak` は変更せず、`-lang JAPANESE` として独立動作します。
- **日本語フォント動的生成**: Windows 標準フォント（`Yu Gothic UI`）からゲーム専用の `FNT5` / `TFH` / `TFD` フォントパックを生成します。
- **自動バックアップ & ワンクリック復元**: 適用前に変更対象ファイルを `_jp_mod_backup/` へ退避し、`uninstall_jp.bat` でいつでも元の状態に戻せます。
- **完全スタンドアロン**: Release ZIP には実行用の軽量 Python ランタイムが同梱されているため、**Python の事前インストールは不要**です（標準ライブラリのみ使用・追加パッケージ不要）。

## 動作環境
- OS: Windows 10 / Windows 11 (64bit)
- Steam版『Star Conflict』
- ※ GitHub リポジトリから直接スクリプトを実行する場合のみ Python 3.10 以降が必要です。

## 導入手順
1. [Releases](https://github.com/nando256/StarConflict-Japanese-Patch/releases) から最新の ZIP をダウンロードし、任意のフォルダ（または Star Conflict のインストールフォルダ内）に展開します。
2. `install_jp.bat` をダブルクリックして実行します（管理者権限の確認が出た場合は「はい」を選択してください）。
3. Steam の起動オプションに `-lang JAPANESE` を指定してゲームを起動します。
   - または `%LOCALAPPDATA%\Targem\StarConflict\user_config.xml` の `cl_language` を `JAPANESE` に設定してください。

## アンインストール方法
1. `uninstall_jp.bat` をダブルクリックして実行します。
2. `_jp_mod_backup/` から元のファイルが自動的に復元され、`data/fonts_japanese.pak` が削除されます。

## 翻訳の編集・貢献
- `translation/all_strings.csv`（UTF-8）を編集し、`install_jp.bat` を再実行すると変更が反映されます。
- 翻訳の修正・改善の Pull Request を歓迎します。

## 免責事項
- 本パッチは非公式のファンメイド MOD であり、開発元・運営元（Targem Games / Gaijin Entertainment）とは一切関係ありません。
- 本パッチの使用によって生じたいかなる損害・不具合についても責任を負いかねます。すべて自己責任にてご利用ください。
