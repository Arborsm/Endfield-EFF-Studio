# 样例当前状态

本文只记录当前有效包和已验证结果。历史 prototype、中间实验和已删除导出不再作为状态依据。

## 梨诺

### 当前包

```text
outputs/exports/梨诺-efmi-static-test-v6-normals
plugin\mods\梨诺-efmi-static-test
```

### 已验证

- 坐标手性修复后，严重手腿/脸部变形和枝条状物理链已消失；
- custom normals 修复后，腿部/皮肤硬边低模感已消失；
- face 主 draw 导出顶点数与 EFMI compact 顶点数一致；
- 材质贴图链路已恢复到可接受状态，用户实机确认“另外一个已经好了”。

### 尚未实现

- OutfitMenu / key toggle 换装；
- 颜色变体；
- physics；
- 全部 LOD 替换；远处切回官方模型仍是已知 LOD0-only 行为。

## 庄方宜 Summer Collection 1.1

### 当前包

```text
outputs/exports/zhuangfangyi-efmi-static-test-v6e-cloth02queue
plugin\mods\zhuangfangyi-efmi-static-test
```

### 当前导出内容

- 17 个默认可见 draw Part；
- 16 个 Material；
- 9 个 EFMI DDS Texture section；
- C2 hairshadow、C8 cloth_02 输出隐藏替换；
- `$swapkey*=1/2` 替代变体默认不导出。

### 已验证

- 坐标手性修复后，严重变形消失；
- custom normals 修复后，硬边低模感消失；
- face 导出顶点数从约 11538 降至 2263；
- 透明泳衣外套 v6e 实机效果已被用户确认可用。

### 透明布料最终路线

`.005` 是上半身薄纱上衣，`.007` 是腰臀处纱裙/围纱。两者使用 diffuse alpha 作为 opacity mask。

v6e 正确做法：

- 克隆官方透明材质 `M_actor_zhuangfy_cloth_02`；
- 不拿不透明 `cloth_01` 手改透明；
- 覆盖 EFMI diffuse/normal/lightmap；
- `.005`：`render_queue=3001`、`_characterRenderQueue=2001`；
- `.007`：`render_queue=3002`、`_characterRenderQueue=2002`。

### 尚未实现

原 mod 说明中的切换仍未转换：

- Alt+5 bra variant；
- Alt+6 panties variant；
- Alt+7 cloth variant；
- Alt+8 shoes variant；
- Ctrl+5 tail；
- Ctrl+6 headwear；
- Ctrl+7 horn；
- Ctrl+8 skirt；
- Ctrl+9 strap；
- Ctrl+] necklet；
- Ctrl+[ handwear；
- Ctrl+I clothcolor；
- Ctrl+L underwearcolor。

同时未实现：OutfitMenu、颜色变体、physics、全部 LOD 替换。

## 当前优先级

1. 实现庄方宜 `$swapkey*` / key toggle 换装语义；
2. 再评估 clothcolor/underwearcolor 材质变体；
3. physics 暂不作为当前优先级；
4. LOD 仍按用户要求暂缓。
