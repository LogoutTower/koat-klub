const SCRIPT = "https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js";

interface TesseractApi {
  recognize: (image: Blob, lang: string) => Promise<{ data: { text: string } }>;
}

declare global {
  interface Window {
    Tesseract?: TesseractApi;
  }
}

let loading: Promise<TesseractApi> | null = null;

export function loadTesseract(): Promise<TesseractApi> {
  if (window.Tesseract) return Promise.resolve(window.Tesseract);
  if (loading) return loading;
  loading = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = SCRIPT;
    script.async = true;
    script.onload = () => {
      if (window.Tesseract) resolve(window.Tesseract);
      else reject(new Error("OCR loaded, but it did not start."));
    };
    script.onerror = () => reject(new Error("Could not download the OCR engine. The image stayed on this phone."));
    document.head.appendChild(script);
  });
  return loading;
}

export async function readSlipImage(file: Blob): Promise<string> {
  const engine = await loadTesseract();
  const result = await engine.recognize(file, "eng");
  return result.data.text || "";
}
