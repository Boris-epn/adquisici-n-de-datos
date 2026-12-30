from decimal import Decimal

import pytest

from src.classical_scraper import extract_book_from_html


@pytest.mark.parametrize("parser", ["html.parser", "lxml"])
def test_stock_desconocido_y_resenas_cero(parser):
    html = """
    <html>
      <body>
        <ul class="breadcrumb">
          <li><a href="/">Home</a></li>
          <li><a href="/catalogue/">Books</a></li>
          <li><a href="/catalogue/category/science/">Science</a></li>
        </ul>

        <div class="product_main">
          <h1>Viaje al espacio</h1>
          <p class="star-rating Four"></p>
        </div>

        <div id="product_gallery">
          <img src="../../media/portada.jpg">
        </div>

        <table class="table table-striped">
          <tr>
            <th>UPC</th>
            <td>00001234</td>
          </tr>
          <tr>
            <th>Price (incl. tax)</th>
            <td>£12.50</td>
          </tr>
          <tr>
            <th>Availability</th>
            <td>In stock</td>
          </tr>
          <tr>
            <th>Number of reviews</th>
            <td>0</td>
          </tr>
        </table>
      </body>
    </html>
    """

    libro, errores = extract_book_from_html(
        html,
        doc_id="revision_boris",
        source_url="https://books.toscrape.com/catalogue/libro/index.html",
        scraped_at="2026-12-29T12:00:00+00:00",
        parser=parser,
    )

    assert libro.book_id == "00001234"
    assert libro.title == "Viaje al espacio"
    assert libro.category == "Science"
    assert libro.description is None
    assert libro.price == Decimal("12.50")
    assert libro.currency == "GBP"
    assert libro.rating == 4

    assert libro.available_stock is None

    assert libro.number_of_reviews == 0

    assert libro.image_url == (
        "https://books.toscrape.com/media/portada.jpg"
    )

    assert {error.field for error in errores} == {"available_stock"}