# Data

Everything here is test data.

- **Customers.** All the customers are invented. `data/*.json` holds six profiles used by the original demo and `data/eval_customers/` holds fourteen more written for the eval suite. Together they are the 20 customers in [the eval suite](../evals/README.md).
- **Watchlist.** `pep_sanctions_list.csv` and the labels in it ("Sanctioned individual", "Politically Exposed Person" and so on) are fictional. They describe no real person.
- **Images.** There are three.
  - `eval_customers/synthetic_passport_b2.jpg` is drawn by [`evals/make_b2_image.py`](../evals/make_b2_image.py). The person and the number on it are invented.
  - `specimen_passport.jpg` was added in the commit "Week 3: app.py with document upload tab, synthetic test documents added". It is printed with the surname SAMPLE, the given names JOHN SPECIMEN, the word SPECIMEN and the document number SPEC0000000. I made this image for testing. It shows no real person.
  - `synthetic_passport_pass.jpg` was added in the same commit. It is printed with the name ANDERSON, MICHAEL JAMES. I made this image for testing. It shows no real person. `inconclusive_document_customer.json` uses it, and that customer has a different name.

Do not add real customer data or genuine identity documents to this folder.
