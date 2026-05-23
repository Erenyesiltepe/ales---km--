from pathlib import Path
import unicodedata

import pikepdf
from pikepdf.models import parse_content_stream, unparse_content_stream


# PDF'lerde bu adlarla gelen katmanlar arka plan / filigran olarak temizlenir.
TARGET_LAYER_KEYWORDS = (
    "background",
    "watermark",
    "filigran",
    "arka plan",
    "arkaplan",
    "katman",
    "osym",
    "olcme",
    "secme",
    "degerlendirme",
)
PARENT_FOLDER = Path(__file__).resolve().parent
OUTPUT_FOLDER = PARENT_FOLDER / "output"
INPUT_FOLDER = PARENT_FOLDER / "input"


def normalize_text(value):
    text = str(value).strip().lower()
    return "".join(
        char
        for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char)
    )


def layer_name_matches(name):
    if name is None:
        return False
    normalized = normalize_text(name)
    return any(keyword in normalized for keyword in TARGET_LAYER_KEYWORDS)


def get_ocg_names(obj, seen=None):
    if seen is None:
        seen = set()

    objgen = getattr(obj, "objgen", None)
    if objgen:
        if objgen in seen:
            return set()
        seen.add(objgen)

    if isinstance(obj, pikepdf.Stream):
        names = get_ocg_names(obj.get("/OC"), seen)
        names.update(get_ocg_names(obj.get("/Resources", {}), seen))
        return names

    if isinstance(obj, pikepdf.Dictionary):
        if obj.get("/Type") == "/OCG":
            name = obj.get("/Name")
            return {str(name)} if name is not None else set()
        if obj.get("/Type") == "/OCMD":
            return get_ocg_names(obj.get("/OCGs", []), seen)

        names = set()
        for value in obj.values():
            names.update(get_ocg_names(value, seen))
        return names

    if isinstance(obj, pikepdf.Array):
        names = set()
        for value in obj:
            names.update(get_ocg_names(value, seen))
        return names

    return set()


def has_target_layer(obj):
    return any(layer_name_matches(name) for name in get_ocg_names(obj))


def resolve_marked_content_properties(operands, resources):
    if len(operands) < 2 or str(operands[0]) != "/OC":
        return None

    properties = operands[1]
    if isinstance(properties, pikepdf.Name):
        page_properties = resources.get("/Properties", {})
        if isinstance(page_properties, pikepdf.Dictionary):
            return page_properties.get(properties)
    return properties


def strip_target_marked_content(instructions, resources):
    cleaned = []
    removed = 0
    skip_depth = 0

    for instruction in instructions:
        operator = str(instruction.operator)

        if skip_depth:
            if operator in {"BDC", "BMC"}:
                skip_depth += 1
            elif operator == "EMC":
                skip_depth -= 1
            continue

        if operator == "BDC":
            properties = resolve_marked_content_properties(
                instruction.operands,
                resources,
            )
            if has_target_layer(properties):
                removed += 1
                skip_depth = 1
                continue

        cleaned.append(instruction)

    return cleaned, removed


def clean_marked_content(container, resources):
    if not isinstance(resources, pikepdf.Dictionary):
        resources = pikepdf.Dictionary()

    try:
        instructions = parse_content_stream(container)
    except Exception:
        return 0

    cleaned, removed = strip_target_marked_content(instructions, resources)
    if not removed:
        return 0

    content = unparse_content_stream(cleaned)
    if isinstance(container, pikepdf.Stream):
        container.write(content)
    else:
        container.contents_coalesce()
        container.Contents.write(content)

    return removed


def clean_xobjects(resources, seen=None):
    if seen is None:
        seen = set()

    if not isinstance(resources, pikepdf.Dictionary):
        return 0

    cleaned = 0
    xobjects = resources.get("/XObject", {})
    if not isinstance(xobjects, pikepdf.Dictionary):
        return cleaned

    for xobject in xobjects.values():
        objgen = getattr(xobject, "objgen", None)
        if objgen:
            if objgen in seen:
                continue
            seen.add(objgen)

        if not isinstance(xobject, pikepdf.Stream):
            continue

        if has_target_layer(xobject.get("/OC")):
            # Referansları bozmamak için XObject'i silmek yerine boşaltıyoruz.
            xobject.write(b"")
            if "/OC" in xobject:
                del xobject.OC
            if "/Resources" in xobject:
                del xobject.Resources
            cleaned += 1
            continue

        if xobject.get("/Subtype") == "/Form":
            xobject_resources = xobject.get("/Resources", {})
            cleaned += clean_marked_content(xobject, xobject_resources)
            cleaned += clean_xobjects(xobject_resources, seen)

    return cleaned


def remove_target_annotations(pdf):
    removed = 0

    for page in pdf.pages:
        annots = page.get("/Annots")
        if not annots:
            continue

        kept_annots = pikepdf.Array()
        for annot in annots:
            if has_target_layer(annot):
                removed += 1
            else:
                kept_annots.append(annot)

        if kept_annots:
            page.Annots = kept_annots
        else:
            del page.Annots

    return removed


def is_target_ocg(obj):
    if not isinstance(obj, pikepdf.Dictionary):
        return False
    if obj.get("/Type") != "/OCG":
        return False
    return layer_name_matches(obj.get("/Name"))


def object_points_to_target(obj, target_objgens):
    objgen = getattr(obj, "objgen", None)
    return bool(objgen and objgen in target_objgens)


def remove_target_refs(obj, target_objgens):
    if isinstance(obj, pikepdf.Array):
        kept = pikepdf.Array()
        for item in obj:
            if object_points_to_target(item, target_objgens):
                continue
            kept.append(remove_target_refs(item, target_objgens))
        return kept

    if isinstance(obj, pikepdf.Dictionary):
        for key, value in list(obj.items()):
            if object_points_to_target(value, target_objgens):
                del obj[key]
            else:
                obj[key] = remove_target_refs(value, target_objgens)

    return obj


def remove_catalog_layers(pdf):
    oc_properties = pdf.Root.get("/OCProperties")
    if not isinstance(oc_properties, pikepdf.Dictionary):
        return 0

    ocgs = oc_properties.get("/OCGs", pikepdf.Array())
    if not isinstance(ocgs, pikepdf.Array):
        return 0

    target_objgens = {
        ocg.objgen
        for ocg in ocgs
        if is_target_ocg(ocg) and getattr(ocg, "objgen", None)
    }

    kept_ocgs = pikepdf.Array()
    removed = 0
    for ocg in ocgs:
        if is_target_ocg(ocg):
            removed += 1
        else:
            kept_ocgs.append(ocg)

    if not removed:
        return 0

    if kept_ocgs:
        oc_properties.OCGs = kept_ocgs
        remove_target_refs(oc_properties, target_objgens)
    else:
        del pdf.Root.OCProperties

    return removed


def clean_pdf(pdf_path, output_path):
    pdf = None
    try:
        pdf = pikepdf.Pdf.open(pdf_path)

        cleaned_xobjects = 0
        for page in pdf.pages:
            cleaned_xobjects += clean_marked_content(page, page.get("/Resources", {}))
            cleaned_xobjects += clean_xobjects(page.get("/Resources", {}))

        removed_annots = remove_target_annotations(pdf)
        removed_catalog = remove_catalog_layers(pdf)

        pdf.remove_unreferenced_resources()
        pdf.save(
            output_path,
            compress_streams=True,
            object_stream_mode=pikepdf.ObjectStreamMode.generate,
        )

        return {
            "ok": True,
            "catalog_layers": removed_catalog,
            "xobjects": cleaned_xobjects,
            "annotations": removed_annots,
            "error": None,
        }
    except Exception as exc:
        return {
            "ok": False,
            "catalog_layers": 0,
            "xobjects": 0,
            "annotations": 0,
            "error": str(exc),
        }
    finally:
        if pdf is not None:
            pdf.close()


def main():
    OUTPUT_FOLDER.mkdir(exist_ok=True)
    pdf_files = sorted(path for path in INPUT_FOLDER.glob("*.pdf") if path.is_file())

    if not pdf_files:
        print("PDF bulunamadı.")
        return

    successful = 0
    failed = 0

    for pdf_path in pdf_files:
        output_path = OUTPUT_FOLDER / pdf_path.name
        print(f"İşleniyor: {pdf_path.name}")

        result = clean_pdf(pdf_path, output_path)
        if result["ok"]:
            successful += 1
            print(
                "   Temizlendi: "
                f"{result['catalog_layers']} katalog katmanı, "
                f"{result['xobjects']} çizim katmanı, "
                f"{result['annotations']} anotasyon"
            )
            print(f"   Kaydedildi: {output_path}")
        else:
            failed += 1
            print(f"   Hata: {result['error']}")

    print(f"\nİşlem bitti. Başarılı: {successful}, başarısız: {failed}")
    print(f"Çıktı klasörü: {OUTPUT_FOLDER}")


if __name__ == "__main__":
    main()
