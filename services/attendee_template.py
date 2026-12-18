"""Build the downloadable Excel attendee template."""

from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side


def build_attendee_template():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Attendees"
    sheet.sheet_view.showGridLines = True
    sheet.sheet_properties.tabColor = "2356FF"
    sheet.merge_cells("A1:E1")
    sheet["A1"] = "SertiPy Seminar Attendees"
    sheet["A1"].font = Font(name="Arial", size=16, bold=True, color="18335A")
    sheet["A1"].alignment = Alignment(vertical="center")
    sheet.row_dimensions[1].height = 30

    sheet.merge_cells("A2:E2")
    sheet["A2"] = (
        "Fill in the blue cells. Name and email are required. "
        "Export as CSV before uploading to the Generator."
    )
    sheet["A2"].font = Font(name="Arial", size=10, italic=True, color="64748B")
    sheet["A2"].alignment = Alignment(vertical="center")
    sheet.row_dimensions[2].height = 22
    sheet.row_dimensions[3].height = 10

    headers = ("No.", "Name", "Email", "Organization", "Student ID")
    header_fill = PatternFill(fill_type="solid", fgColor="203864")
    entry_fill = PatternFill(fill_type="solid", fgColor="DDEBF7")
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Arial", size=10, color="1F2937")
    thin_border = Side(style="thin", color="B7C9D6")

    for column, title in enumerate(headers, start=1):
        cell = sheet.cell(row=4, column=column, value=title)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = Border(
            left=thin_border,
            right=thin_border,
            top=thin_border,
            bottom=thin_border,
        )
    sheet.row_dimensions[4].height = 30

    for row_number in range(5, 25):
        number = sheet.cell(row=row_number, column=1, value=row_number - 4)
        number.font = body_font
        number.alignment = Alignment(horizontal="center", vertical="center")
        for column in range(1, 6):
            cell = sheet.cell(row=row_number, column=column)
            cell.border = Border(
                left=thin_border,
                right=thin_border,
                top=thin_border,
                bottom=thin_border,
            )
            if column > 1:
                cell.fill = entry_fill
                cell.font = body_font
                cell.alignment = Alignment(vertical="center")
                cell.number_format = "@"
        sheet.row_dimensions[row_number].height = 24

    for column, width in {
        "A": 8,
        "B": 34,
        "C": 40,
        "D": 25,
        "E": 20,
    }.items():
        sheet.column_dimensions[column].width = width

    sheet.freeze_panes = "B5"
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.print_title_rows = "1:4"
    sheet.print_area = "A1:E24"

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
