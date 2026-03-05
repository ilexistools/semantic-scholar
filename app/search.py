from app.semantic_scholar.search import bulk_search

def run():
    i = 0
    for paper in bulk_search(
        "Deep Learning", 
        max_results=10, 
        batch_size=5, 
        open_access_pdf_only=False,
        verbose=True,
        min_interval=2.0, 
        ):
        i += 1
        print(f"{i}: {paper['title']}")
    

if __name__ == "__main__":
    run()