// Works out what a bottle is from a photo, a barcode or a typed name.
//
//   const r = await BottleLookup.find({file, barcode, name});   // any one of them
//   const better = await BottleLookup.more(r);                  // slower, searches the web
//
// r.status is 'match' (Lloid has it: r.match.name), 'found' or 'not_found'. r.fields holds the
// values and r.sources says where each came from: 'label', 'looked_up' or 'inferred'.
// Both reject with an Error whose message can be shown as it is.
const BottleLookup = (() => {
  const FIELDS = ['Name', 'Category', 'Style', 'Country', 'Region', 'Age', 'ABV', 'Producer'];
  const here = document.currentScript.src.replace(/[^/]*$/, '');
  let reader = null;       // the barcode reader is 1 MB, so it loads with the first photo
  let kept = '';

  function loadReader() {
    reader = reader || new Promise((resolve, reject) => {
      const s = document.createElement('script');
      s.src = here + 'vendor/zxing-reader.js';
      s.onload = () => {
        ZXingWASM.prepareZXingModule({overrides: {locateFile: () => here + 'vendor/zxing_reader.wasm'}});
        resolve(ZXingWASM);
      };
      s.onerror = () => { reader = null; reject(new Error('barcode reader did not load')); };
      document.head.append(s);
    });
    return reader;
  }

  // Browsers only allow a live camera scanner over https, and Lloid runs over http, so the
  // code is read from the photo. Never fails: a photo without a barcode is the normal case.
  async function readBarcode(file) {
    try {
      const zxing = await loadReader();
      const found = await zxing.readBarcodes(file, {
        formats: ['EAN13', 'EAN8', 'UPCA', 'UPCE'], tryHarder: true, maxNumberOfSymbols: 1});
      return found.length && found[0].isValid ? found[0].text : '';
    } catch (e) {
      console.warn('Barcode:', e);
      return '';
    }
  }

  // Phone photos are 3 to 6 MB. This is as sharp as Claude needs and far quicker to send.
  async function shrink(file, longest = 2000) {
    if (!file.type.startsWith('image/')) return file;
    const url = URL.createObjectURL(file);
    try {
      const img = new Image();
      img.src = url;
      await img.decode();
      const scale = Math.min(1, longest / Math.max(img.naturalWidth, img.naturalHeight));
      const canvas = document.createElement('canvas');
      canvas.width = Math.round(img.naturalWidth * scale);
      canvas.height = Math.round(img.naturalHeight * scale);
      canvas.getContext('2d').drawImage(img, 0, 0, canvas.width, canvas.height);
      return await new Promise(done => canvas.toBlob(b => done(b || file), 'image/jpeg', 0.85));
    } catch (e) {
      return file;         // a format this browser can't open; the server will say so
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  async function send(url, options) {
    let res;
    try {
      res = await fetch(url, {method: 'POST', ...options});
    } catch (e) {
      throw new Error('Could not reach Lloid. Check your connection.');
    }
    const data = await res.json().catch(() => null);
    if (!data || !data.success) throw new Error((data && data.error) || 'The lookup did not work. Try again.');
    return data;
  }

  async function find({file, barcode, name, kind}) {
    const form = new FormData();
    const keep = kept;
    kept = '';
    if (file) {
      const isImage = file.type.startsWith('image/');
      const [small, code] = await Promise.all([shrink(file), isImage ? readBarcode(file) : '']);
      form.append('image', small, isImage ? 'bottle.jpg' : file.name);
      barcode = barcode || code;
    }
    if (barcode) form.append('barcode', barcode);
    if (name) form.append('name', name);
    if (kind) form.append('kind', kind);
    const result = await send('/bottles/lookup', {body: form});
    result.barcode = result.barcode || keep;
    return result;
  }

  const more = result => send('/bottles/lookup/more', {
    headers: {'Content-Type': 'application/json'}, body: JSON.stringify(result)});

  // After an unknown barcode, the next photo is the same bottle's front label.
  const keepBarcode = code => { kept = code; };

  return {FIELDS, find, more, keepBarcode};
})();
