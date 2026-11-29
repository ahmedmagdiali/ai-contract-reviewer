# Test fixtures

- `arabic_contract_chrome.pdf`: a short Arabic contract (Arial, A4, with a two-column block)
  printed to PDF by headless Chrome, as real-world Arabic PDFs are produced by browsers and
  word processors. It is used to test Arabic reading order; such a file can't be generated
  in-process without platform-specific fonts. The text is synthetic.
- `arabic/`: the synthetic contract in `arabic/source.txt` rendered to PDF by three producers:
  Chrome print-to-PDF (`chrome_arial.pdf`, `chrome_tahoma.pdf`, `chrome_geeza.pdf`), MuPDF's
  HTML layout (`mupdf_html.pdf`, fonts subset) and ReportLab with arabic-reshaper/python-bidi
  (`reportlab_reshaper.pdf`; the reshaper strips diacritics, so that file has none). Used by
  `test_arabic_extraction.py` to measure extraction against the source text.
