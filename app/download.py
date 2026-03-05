import os 
from app.semantic_scholar.search import bulk_search
from app.semantic_scholar.search import download_pdf

def run():
    output_dir = "pdfs"
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    for paper in bulk_search(
        "Deep Learning", 
        max_results=10, 
        batch_size=5, 
        open_access_pdf_only=False,
        verbose=False,
        min_interval=2.0, 
        ):
        if paper['isOpenAccess']:
            paper_id = paper['paperId']
            url = paper['openAccessPdf']['url']
            filename = os.path.join(output_dir, f"{paper_id}.pdf")
            try:
                download_pdf(url, filename, verbose=True)
            except Exception as e:
                print(f"Failed to download {paper_id}: {e}")

if __name__ == "__main__":
    run()
    