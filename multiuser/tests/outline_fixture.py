import io

from reportlab.pdfgen import canvas


def outlined_pdf(pages=2, mixed=False):
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=(1785, 2526))
    letters = {
        "A": [[(0, 0), (3, 9), (6, 0)], [(1, 3), (5, 3)]],
        "D": [[(0, 0), (0, 9), (4, 9), (6, 7), (6, 2), (4, 0), (0, 0)]],
        "T": [[(0, 9), (6, 9)], [(3, 9), (3, 0)]],
        "E": [[(6, 9), (0, 9), (0, 0), (6, 0)], [(0, 4.5), (5, 4.5)]],
        "S": [
            [
                (6, 8),
                (5, 9),
                (1, 9),
                (0, 8),
                (0, 6),
                (1, 5),
                (5, 4),
                (6, 3),
                (6, 1),
                (5, 0),
                (1, 0),
                (0, 1),
            ]
        ],
    }
    for page in range(pages):
        if mixed and page == 0:
            pdf.drawString(100, 2200, "Normal text")
        else:
            pdf.scale(6, 6)
            pdf.setLineWidth(1)
            for y in (350, 325, 300):
                for index, char in enumerate("DATA TEST DATA"):
                    for points in letters.get(char, []):
                        line = pdf.beginPath()
                        x = 22 + index * 9
                        line.moveTo(x + points[0][0], y + points[0][1])
                        for dx, dy in points[1:]:
                            line.lineTo(x + dx, y + dy)
                        pdf.drawPath(line)
        pdf.showPage()
    pdf.save()
    return output.getvalue()
