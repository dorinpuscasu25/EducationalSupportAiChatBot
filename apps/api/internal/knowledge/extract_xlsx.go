package knowledge

import (
	"archive/zip"
	"encoding/xml"
	"fmt"
	"io"
	"path"
	"strconv"
	"strings"
)

// maxSheetRunes stops reading once a workbook has produced far more text than
// a question can carry.
const maxSheetRunes = 60000

// extractXLSX renders a workbook for the model: one block per filled row, each
// value with its cell address and formula, so an answer can point at a cell
// ("B12"). Values are the ones saved by the spreadsheet app; nothing is
// recalculated here.
func extractXLSX(file string) ([]Block, error) {
	zr, err := zip.OpenReader(file)
	if err != nil {
		return nil, fmt.Errorf("xlsx invalid: %w", err)
	}
	defer zr.Close()

	var workbook struct {
		Sheets []struct {
			Name  string `xml:"name,attr"`
			State string `xml:"state,attr"`
			RelID string `xml:"http://schemas.openxmlformats.org/officeDocument/2006/relationships id,attr"`
		} `xml:"sheets>sheet"`
	}
	if err := unmarshalZipXML(&zr.Reader, "xl/workbook.xml", &workbook); err != nil {
		return nil, err
	}
	var rels struct {
		Items []struct {
			ID     string `xml:"Id,attr"`
			Target string `xml:"Target,attr"`
		} `xml:"Relationship"`
	}
	if err := unmarshalZipXML(&zr.Reader, "xl/_rels/workbook.xml.rels", &rels); err != nil {
		return nil, err
	}
	targets := map[string]string{}
	for _, r := range rels.Items {
		target := strings.TrimPrefix(r.Target, "/")
		if !strings.HasPrefix(target, "xl/") {
			target = path.Join("xl", target)
		}
		targets[r.ID] = target
	}
	shared, err := sharedStrings(&zr.Reader)
	if err != nil {
		return nil, err
	}

	var blocks []Block
	total := 0
	for _, sheet := range workbook.Sheets {
		if sheet.State != "" && sheet.State != "visible" {
			continue
		}
		entry := findZipEntry(&zr.Reader, targets[sheet.RelID])
		if entry == nil {
			continue // charts and other non-grid sheets
		}
		rows, err := sheetRows(entry, shared, maxSheetRunes-total)
		if err != nil {
			return nil, fmt.Errorf("foaia %q: %w", sheet.Name, err)
		}
		if len(rows) == 0 {
			continue
		}
		blocks = append(blocks, Block{Text: "Foaia: " + sheet.Name, Heading: true})
		for _, row := range rows {
			total += len([]rune(row))
			blocks = append(blocks, Block{Text: row})
		}
		if total >= maxSheetRunes {
			break
		}
	}
	return blocks, nil
}

// richText is a string item: plain text or formatted runs. Phonetic runs
// (rPh) are deliberately not read.
type richText struct {
	Text string `xml:"t"`
	Runs []struct {
		Text string `xml:"t"`
	} `xml:"r"`
}

func (r richText) String() string {
	var b strings.Builder
	b.WriteString(r.Text)
	for _, run := range r.Runs {
		b.WriteString(run.Text)
	}
	return b.String()
}

func sharedStrings(zr *zip.Reader) ([]string, error) {
	if findZipEntry(zr, "xl/sharedStrings.xml") == nil {
		return nil, nil // a workbook with numbers only
	}
	var table struct {
		Items []richText `xml:"si"`
	}
	if err := unmarshalZipXML(zr, "xl/sharedStrings.xml", &table); err != nil {
		return nil, err
	}
	out := make([]string, len(table.Items))
	for i, item := range table.Items {
		out[i] = item.String()
	}
	return out, nil
}

type sheetCell struct {
	Ref     string   `xml:"r,attr"`
	Type    string   `xml:"t,attr"`
	Value   string   `xml:"v"`
	Formula string   `xml:"f"`
	Inline  richText `xml:"is"`
}

func (c sheetCell) text(shared []string) string {
	value := c.Value
	switch c.Type {
	case "s":
		i, err := strconv.Atoi(strings.TrimSpace(c.Value))
		if err != nil || i < 0 || i >= len(shared) {
			return ""
		}
		value = shared[i]
	case "inlineStr":
		value = c.Inline.String()
	case "b":
		value = map[string]string{"1": "ADEVĂRAT", "0": "FALS"}[c.Value]
	case "", "n":
		// 0.30000000000000004 is noise to the reader.
		if f, err := strconv.ParseFloat(c.Value, 64); err == nil {
			value = strconv.FormatFloat(f, 'f', -1, 64)
			if i := strings.IndexByte(value, '.'); i >= 0 && len(value)-i > 5 {
				value = strconv.FormatFloat(f, 'f', 4, 64)
			}
		}
	}
	return strings.Join(strings.Fields(value), " ")
}

func sheetRows(entry *zip.File, shared []string, limit int) ([]string, error) {
	rc, err := entry.Open()
	if err != nil {
		return nil, err
	}
	defer rc.Close()
	dec := xml.NewDecoder(io.LimitReader(rc, 100<<20))
	var rows []string
	size := 0
	for size < limit {
		tok, err := dec.Token()
		if err == io.EOF {
			break
		}
		if err != nil {
			return nil, err
		}
		start, ok := tok.(xml.StartElement)
		if !ok || start.Name.Local != "row" {
			continue
		}
		var row struct {
			Cells []sheetCell `xml:"c"`
		}
		if err := dec.DecodeElement(&row, &start); err != nil {
			return nil, err
		}
		var parts []string
		filled := false
		for _, c := range row.Cells {
			value, formula := c.text(shared), strings.TrimSpace(c.Formula)
			if value == "" && formula == "" {
				continue
			}
			// Templates carry hundreds of formulas over empty rows.
			filled = filled || (value != "" && (formula == "" || value != "0"))
			part := c.Ref + ": " + value
			if formula != "" {
				part += " (=" + formula + ")"
			}
			parts = append(parts, part)
		}
		if !filled {
			continue
		}
		text := strings.Join(parts, " | ")
		size += len([]rune(text))
		rows = append(rows, text)
	}
	return rows, nil
}

func findZipEntry(zr *zip.Reader, name string) *zip.File {
	for _, f := range zr.File {
		if name != "" && f.Name == name {
			return f
		}
	}
	return nil
}

func unmarshalZipXML(zr *zip.Reader, name string, into any) error {
	data, err := readZipEntry(zr, name)
	if err != nil {
		return err
	}
	return xml.Unmarshal(data, into)
}
