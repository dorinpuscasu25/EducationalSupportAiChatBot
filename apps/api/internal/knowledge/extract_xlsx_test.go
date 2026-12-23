package knowledge

import (
	"archive/zip"
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestExtractXLSX(t *testing.T) {
	file := filepath.Join(t.TempDir(), "pl.xlsx")
	f, err := os.Create(file)
	if err != nil {
		t.Fatal(err)
	}
	zw := zip.NewWriter(f)
	const rel = `xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"`
	for name, body := range map[string]string{
		"xl/workbook.xml": `<workbook ` + rel + `><sheets><sheet name="P&amp;L" r:id="rId2"/><sheet name="Ascuns" state="hidden" r:id="rId1"/></sheets></workbook>`,
		"xl/_rels/workbook.xml.rels": `<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/>
			<Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>`,
		"xl/sharedStrings.xml":     `<sst><si><t>Total</t></si><si><r><t>Venituri </t></r><r><t>salon</t></r></si></sst>`,
		"xl/worksheets/sheet1.xml": `<worksheet><sheetData><row><c r="A1"><v>999</v></c></row></sheetData></worksheet>`,
		"xl/worksheets/sheet2.xml": `<worksheet><sheetData>
			<row r="1"><c r="A1" t="s"><v>1</v></c><c r="B1"><v>30000</v></c><c r="C1"><v>0.30000000000000004</v></c></row>
			<row r="2"><c r="A2" t="s"><v>0</v></c><c r="B2"><f>SUM(B1:B1)</f><v>30000</v></c></row>
			<row r="3"><c r="B3"><f>SUM(B9:B9)</f><v>0</v></c></row>
			<row r="4"><c r="A4" t="inlineStr"><is><t>Chirie</t></is></c><c r="B4" t="e"><v>#REF!</v></c></row>
		</sheetData></worksheet>`,
	} {
		w, _ := zw.Create(name)
		_, _ = w.Write([]byte(body))
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}
	f.Close()

	blocks, err := Extract(context.Background(), file)
	if err != nil {
		t.Fatal(err)
	}
	var lines []string
	for _, b := range blocks {
		lines = append(lines, b.Text)
	}
	want := []string{
		"Foaia: P&L",
		"A1: Venituri salon | B1: 30000 | C1: 0.3000",
		"A2: Total | B2: 30000 (=SUM(B1:B1))",
		"A4: Chirie | B4: #REF!",
	}
	if strings.Join(lines, "\n") != strings.Join(want, "\n") {
		t.Errorf("got:\n%s\nwant:\n%s", strings.Join(lines, "\n"), strings.Join(want, "\n"))
	}
	if SupportedExtensions[".xlsx"] {
		t.Error("spreadsheets are for chat attachments; the folder indexer must not pick them up")
	}
}
