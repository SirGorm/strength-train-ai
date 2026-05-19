# Third-Party Notices

This project bundles and redistributes binaries, ONNX models, and runtime
libraries from the following projects. All copyrights and trademarks
remain with their respective owners. Full upstream license texts follow
each entry; the upstream sources of truth are linked.

---

## 1. Azure Kinect Sensor SDK

**Files:** `depth_images/k4a.dll`, `depth_images/k4arecord.dll`, `depth_images/depthengine_2_0.dll`

**Source:** https://github.com/microsoft/Azure-Kinect-Sensor-SDK
**License:** MIT
**Copyright:** © Microsoft Corporation

```
MIT License

Copyright (c) Microsoft Corporation. All rights reserved.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
```

---

## 2. Azure Kinect Body Tracking SDK

**Files:** `depth_images/k4abt.dll`, `depth_images/dnn_model_2_0_op11.onnx`, `depth_images/dnn_model_2_0_lite_op11.onnx`

**Source:** https://learn.microsoft.com/azure/kinect-dk/body-sdk-download
**License:** Microsoft Software License Terms (proprietary EULA — NOT open source)
**Copyright:** © Microsoft Corporation

The Azure Kinect Body Tracking SDK is licensed under a custom Microsoft EULA,
not MIT. Redistribution of `k4abt.dll` and the ONNX skeleton models is
permitted as part of an end-user application that consumes the SDK, but the
full license terms must be respected. The authoritative license file is
`LICENSE.txt` shipped with the SDK installer. Key obligations include:

- Preserve all copyright and proprietary notices on the redistributed files.
- Do not reverse-engineer, decompile, or disassemble the binaries.
- Do not remove or alter any third-party notices.

Users who clone this repository assume the same obligations. Refer to the
official EULA at https://www.microsoft.com/en-us/download/details.aspx?id=104221
for the complete terms.

---

## 3. ONNX Runtime

**Files:** `depth_images/onnxruntime.dll`, `depth_images/onnxruntime_providers_cuda.dll`, `depth_images/onnxruntime_providers_shared.dll`, `depth_images/onnxruntime_providers_tensorrt.dll`

**Source:** https://github.com/microsoft/onnxruntime
**License:** MIT
**Copyright:** © Microsoft Corporation; © LF AI & Data Foundation contributors

```
MIT License

Copyright (c) Microsoft Corporation

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
```

---

## 4. DirectML

**Files:** `depth_images/directml.dll`

**Source:** https://github.com/microsoft/DirectML
**License:** MIT
**Copyright:** © Microsoft Corporation

```
MIT License

Copyright (c) Microsoft Corporation. All rights reserved.

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.
```

---

## 5. Orbbec SDK

**Files:** `depth_images/OrbbecSDK.dll`

**Source:** https://github.com/orbbec/OrbbecSDK
**License:** Apache License 2.0
**Copyright:** © Orbbec Inc.

```
                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/

   Licensed under the Apache License, Version 2.0 (the "License");
   you may not use this file except in compliance with the License.
   You may obtain a copy of the License at

       http://www.apache.org/licenses/LICENSE-2.0

   Unless required by applicable law or agreed to in writing, software
   distributed under the License is distributed on an "AS IS" BASIS,
   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
   See the License for the specific language governing permissions and
   limitations under the License.
```

Full Apache 2.0 text: https://www.apache.org/licenses/LICENSE-2.0

---

## 6. Sifi Bridge

**Files:** `sifibridge.exe`

**Source:** Sifi Labs Inc. (proprietary distribution)
**License:** Proprietary — refer to vendor documentation
**Copyright:** © Sifi Labs Inc.

`sifibridge.exe` is a vendor-supplied binary distributed with Sifi BioPoint
biosensor hardware. Redistribution is governed by Sifi Labs' end-user
license terms. Contact Sifi Labs (https://sifilabs.com) for licensing
questions.

---

## Reporting issues

If you believe any redistribution in this repository violates a license
obligation, please open an issue on GitHub.
