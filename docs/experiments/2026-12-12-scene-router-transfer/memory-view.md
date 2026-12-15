# Locate a learned image in Memory

1. In the desktop choose **Memory → Persistent ANPM → Image graphs**. The overview groups each admitted scene under **Image generation**. Select a scene in the pathway menu, or click its procedure in the overview.
2. For the original teacher studio, select **Studio still life · tangerine-orange ring, cobalt-blue sphere · 9dea2203**. The full view has **51 construction instructions and 83 typed connections**. The enclosing concept and admission contract add two navigation nodes and two ownership links.
3. In **Nodes**, choose **Meshes**, then **#17 ring · Mesh**. Its two inputs are **#15 TorusGeometry** and **#16 MeshStandardMaterial**. The inspector shows how those inputs were bound, including the material’s stored orange color `#ff8a2a`.
4. Enable **Neighbors only** to see the ring, its producers and the instructions using it. This neighborhood has eight nodes and eleven connections. Seven connections touch the ring mesh directly. The others order changes to its properties. Use **Follow edge** to move to the material or any connected operation. **Storage fields** shows the selected instruction’s opcode, byte offset, record length and bytes.
5. Switch **2D / 3D** to view the same selected node and edges. Clear **Neighbors only** for the entire scene. Drag to orbit in 3D, scroll to zoom, or use **Fit view**.

The four personal records we inspected contained 51 nodes/83 edges for the original studio, 48/78 for each of two separately taught studio scenes, and 87/125 for the lighthouse. The 3D placement is a layout of the persisted program. Its coordinates do not encode the physical positions of the ring or sphere. The inspector reports stored colors and construction arguments. The renderer’s per-request material changes are visible in its inference receipt.

![Real WSLg Memory view of the original studio’s ring mesh and connected nodes](memory-scene.png)

This 1280 × 825 image was captured directly from the Tk window in WSLg. The smoke check exercised both scene selectors, the node filter, a typed material edge, physical canvas hit testing in each view, and opening a second admitted graph by ID. All personal checkpoint file hashes matched before and after inspection. [Native test receipt](native-memory-scene.json) · [Reproducible interaction and X11 capture](verify-native-memory.py) · [UI regressions](native-memory-ui-regressions.log)
