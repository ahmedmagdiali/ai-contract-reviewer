# Test fixtures

- `arabic_contract_chrome.pdf`: a short Arabic contract (Arial, A4, with a two-column block)
  printed to PDF by headless Chrome, as real-world Arabic PDFs are produced by browsers and
  word processors. It is used to test Arabic reading order; such a file can't be generated
  in-process without platform-specific fonts. The text is synthetic.
