# AI-document-extraction-system (Using OCR)


# Single image file

- The image goes to ocr(), which picks Tesseract or PaddleOCR.
- That engine’s text is saved as the .txt file.

# PDF or Word file

- PyMuPDF (for PDFs) or python-docx (for Word files) reads the document from start to end.
- Embedded text is copied as it is.
- When it reaches an image, that image is sent to ocr(), and the returned text is inserted at that spot.
- The result is one .txt file with the text and the OCR output in reading order