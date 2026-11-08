/** Prepared drawing pixels are artifacts, stored separately from canonical project geometry. */
import type {ReviewSheet} from './aiReview';
import { desktopRequest, desktopSettings, trackDesktopWrite } from './desktopTransport';
export function reviewAssetId(sheet:Pick<ReviewSheet,'sourceHash'|'modelVersion'|'pipelineVersion'|'width'|'height'>):string {
  return [sheet.sourceHash,sheet.modelVersion,sheet.pipelineVersion,`${sheet.width}x${sheet.height}`].join(':');
}
function database():Promise<IDBDatabase> {
  return new Promise((resolve,reject)=>{
    const request=indexedDB.open('gh3d-review-assets',1);
    request.onupgradeneeded=()=>request.result.createObjectStore('sheets');
    request.onsuccess=()=>resolve(request.result);
    request.onerror=()=>reject(request.error);
  });
}
export async function reviewImage(sheet:ReviewSheet,original=false):Promise<string|null> {
  const image=original?sheet.originalImage:sheet.image;
  const key=reviewAssetId(sheet)+(original?':original':'');
  if (desktopSettings()) {
    if (image) await trackDesktopWrite(`drawing:${key}`,()=>desktopRequest('image', { method: 'PUT', body: JSON.stringify(image) }, { id: key }));
    return image ?? desktopRequest<string | null>('image', {}, { id: key });
  }
  const db=await database();
  try {
    return await new Promise<string|null>((resolve,reject)=>{
      const tx=db.transaction('sheets',image?'readwrite':'readonly');
      const request=image?tx.objectStore('sheets').put(image,key):tx.objectStore('sheets').get(key);
      let value:string|null=image??null;
      request.onsuccess=()=>{if(!image)value=typeof request.result==='string'?request.result:null;};
      tx.oncomplete=()=>resolve(value);
      tx.onerror=()=>reject(tx.error);
      tx.onabort=()=>reject(tx.error??new Error('Source image storage failed'));
    });
  } finally {db.close();}
}
