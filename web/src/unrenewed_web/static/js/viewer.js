/* Deep-zoom scan viewer: OpenSeadragon on a IIIF Image API service, with the
 * catalog entry highlighted. Markup:
 *   <div class="viewer" data-iiif="…/info.json" data-boxes="[[x,y,w,h], …]"></div>
 *   <button data-viewer-action="in|out|home|full" data-viewer-for="id">
 */
(function () {
  "use strict";
  if (typeof OpenSeadragon === "undefined") return;

  function union(boxes) {
    var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    boxes.forEach(function (b) {
      x0 = Math.min(x0, b[0]); y0 = Math.min(y0, b[1]);
      x1 = Math.max(x1, b[0] + b[2]); y1 = Math.max(y1, b[1] + b[3]);
    });
    return [x0, y0, x1 - x0, y1 - y0];
  }

  function init(el) {
    var boxes = [];
    try { boxes = JSON.parse(el.getAttribute("data-boxes") || "[]"); } catch (e) { boxes = []; }
    var viewer = OpenSeadragon({
      element: el,
      tileSources: el.getAttribute("data-iiif"),
      showNavigationControl: false,
      showNavigator: false,
      crossOriginPolicy: "Anonymous",
      visibilityRatio: 0.5,
      minZoomImageRatio: 0.6,
      maxZoomPixelRatio: 3,
      animationTime: 0.6,
      gestureSettingsMouse: { clickToZoom: false, dblClickToZoom: true },
      preserveImageSizeOnResize: true
    });

    function focus(immediately) {
      var item = viewer.world.getItemAt(0);
      if (!item) return;
      if (!boxes.length) { viewer.viewport.goHome(immediately); return; }
      var u = union(boxes), pad = Math.max(u[2], u[3]) * 0.12;
      viewer.viewport.fitBounds(
        item.imageToViewportRectangle(u[0] - pad, u[1] - pad, u[2] + 2 * pad, u[3] + 2 * pad),
        immediately
      );
    }

    viewer.addHandler("open", function () {
      var item = viewer.world.getItemAt(0);
      boxes.forEach(function (b) {
        var mark = document.createElement("div");
        mark.className = "scan-highlight";
        mark.setAttribute("aria-hidden", "true");
        viewer.addOverlay({ element: mark, location: item.imageToViewportRectangle(b[0], b[1], b[2], b[3]) });
      });
      focus(true);
      // The container may still be settling (fonts, layout): focus again next frames.
      window.requestAnimationFrame(function () {
        window.requestAnimationFrame(function () {
          focus(true);
          el.setAttribute("data-ready", "true");
        });
      });
    });
    viewer.addOnceHandler("resize", function () { focus(true); });
    viewer.addHandler("open-failed", function () {
      el.setAttribute("data-ready", "failed");
      el.textContent = "The scan could not be loaded. Use the image link below instead.";
    });

    document.querySelectorAll('[data-viewer-for="' + el.id + '"]').forEach(function (btn) {
      btn.addEventListener("click", function () {
        var action = btn.getAttribute("data-viewer-action");
        if (action === "in") viewer.viewport.zoomBy(1.4);
        else if (action === "out") viewer.viewport.zoomBy(1 / 1.4);
        else if (action === "home") viewer.viewport.goHome();
        else if (action === "entry") focus(false);
        else if (action === "full") viewer.setFullScreen(!viewer.isFullPage());
        viewer.viewport.applyConstraints();
      });
    });
  }

  document.querySelectorAll(".viewer[data-iiif]").forEach(init);
})();
