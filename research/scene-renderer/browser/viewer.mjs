// The generated module runs in a dedicated worker. Only the controller owns this document.
window.startSceneJob = ({ width, height, probe }) => new Promise((resolve, reject) => {
  const canvas = document.querySelector("canvas");
  canvas.width = width;
  canvas.height = height;
  const workerPath = "/engine.mjs";
  const worker = new Worker(workerPath, { type: "module" });
  const channel = new MessageChannel();
  function stop() {
    channel.port1.close();
    worker.terminate();
  }
  worker.onerror = event => { stop(); reject(new Error(event.message || "Scene worker failed")); };
  channel.port1.onmessage = ({ data }) => {
    try {
      if (data.bitmap) {
        canvas.getContext("bitmaprenderer").transferFromImageBitmap(data.bitmap);
        data.bitmap.close();
        delete data.bitmap;
      }
      resolve(data);
    } catch (error) {
      reject(error);
    } finally {
      stop();
    }
  };
  worker.postMessage({ width, height, probe, port: channel.port2 }, [channel.port2]);
});
