"""Build the network-free supplement and raw response-width table."""
from pathlib import Path
import json
import csv


def build():
    base = Path('reports/timing-review')
    data = [json.loads((base / (name+'.json')).read_text()) for name in ('missing','missing-days','width')]
    raw = Path(__file__).with_name("reader.html").read_text()
    payload=json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False)
    assert '</script' not in payload.lower() and raw.count('__EVIDENCE__') == 1
    result = raw.replace('__EVIDENCE__',payload)
    (base/'index.html').write_text(result)
    with (base/'width.csv').open('w',newline='') as f:
        writer=csv.writer(f)
        writer.writerow(['period','quote_shift_ms','n_shock','n_control','q25_ms','q75_ms','width_ms',
                         'hour_pointwise_lower_ms','hour_pointwise_upper_ms','endpoint_cents','translated_width_ms'])
        for k,v in data[-1]['periods'].items():
            sel=v["fixed"]
            for row in v['rows']:
                writer.writerow([k,row["offset_ms"],sel["shocks"],sel["controls"],row["q25_ms"],row["q75_ms"],
                                 *row["width_ms"],row["end_cents"],sel["translated_width_ms"][0]])

if __name__=='__main__':
    build()
