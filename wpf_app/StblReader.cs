using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Text;

namespace SimKitPanel
{
    /// <summary>
    /// Universal Sims 4 DBPF v2.x STBL (0x220557DA) multi-language string table reader.
    /// Reads localized strings directly from any third-party mod's .package files in ANY language
    /// without hardcoding mod names or translations.
    /// </summary>
    public static class StblReader
    {
        private const uint STBL_TYPE = 0x220557DA;
        private const ushort COMP_NONE = 0x0000;
        private const ushort COMP_ZLIB = 0x5A42;
        private const ushort COMP_REFPACK = 0xFFFF;

        /// <summary>EA RefPack ("internal" 0xFFFF) decompression, used by the game's own Strings_*.package.</summary>
        public static byte[] RefPackDecompress(byte[] src)
        {
            try
            {
                if (src == null || src.Length < 5 || src[1] != 0xFB) return null;
                int flags = src[0];
                bool big = (flags & 0x80) != 0;
                int pos = 2;
                int sizeLen = big ? 4 : 3;
                if ((flags & 0x01) != 0) pos += sizeLen; // optional compressed size
                long outSize = 0;
                for (int i = 0; i < sizeLen; i++) outSize = (outSize << 8) | src[pos++];
                if (outSize <= 0 || outSize > 256L * 1024 * 1024) return null;
                var dst = new byte[outSize];
                int o = 0;
                while (pos < src.Length)
                {
                    int b0 = src[pos++];
                    int plain, copy = 0, offset = 0;
                    bool stop = false;
                    if (b0 < 0x80)
                    {
                        int b1 = src[pos++];
                        plain = b0 & 0x03;
                        copy = ((b0 & 0x1C) >> 2) + 3;
                        offset = ((b0 & 0x60) << 3) + b1 + 1;
                    }
                    else if (b0 < 0xC0)
                    {
                        int b1 = src[pos++], b2 = src[pos++];
                        plain = (b1 & 0xC0) >> 6;
                        copy = (b0 & 0x3F) + 4;
                        offset = ((b1 & 0x3F) << 8) + b2 + 1;
                    }
                    else if (b0 < 0xE0)
                    {
                        int b1 = src[pos++], b2 = src[pos++], b3 = src[pos++];
                        plain = b0 & 0x03;
                        copy = ((b0 & 0x0C) << 6) + b3 + 5;
                        offset = ((b0 & 0x10) << 12) + (b1 << 8) + b2 + 1;
                    }
                    else if (b0 < 0xFC)
                    {
                        plain = ((b0 & 0x1F) << 2) + 4;
                    }
                    else
                    {
                        plain = b0 & 0x03;
                        stop = true;
                    }
                    if (o + plain > dst.Length || pos + plain > src.Length) return null;
                    Buffer.BlockCopy(src, pos, dst, o, plain);
                    pos += plain;
                    o += plain;
                    if (copy > 0)
                    {
                        int from = o - offset;
                        if (from < 0 || o + copy > dst.Length) return null;
                        for (int i = 0; i < copy; i++) dst[o++] = dst[from + i];
                    }
                    if (stop) break;
                }
                return dst;
            }
            catch
            {
                return null;
            }
        }

        /// <summary>
        /// Read the decompressed STBL bytes of the given language from a package (used for the game's own
        /// Strings_XXX.package, which is far too large to turn into a full dictionary eagerly).
        /// </summary>
        public static byte[] ReadRawStbl(string pkgPath, byte wantLang)
        {
            try
            {
                using (var fs = new FileStream(pkgPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                using (var br = new BinaryReader(fs))
                {
                    if (fs.Length < 96) return null;
                    byte[] magic = br.ReadBytes(4);
                    if (magic[0] != 'D' || magic[1] != 'B' || magic[2] != 'P' || magic[3] != 'F') return null;
                    fs.Position = 36;
                    uint indexCount = br.ReadUInt32();
                    uint idxOff32 = br.ReadUInt32();
                    fs.Position = 64;
                    ulong idxOff64 = br.ReadUInt64();
                    long idxOff = idxOff32 != 0 ? (long)idxOff32 : (long)idxOff64;
                    if (idxOff <= 0 || idxOff >= fs.Length || indexCount == 0 || indexCount > 200000) return null;
                    fs.Position = idxOff;
                    uint flags = br.ReadUInt32();
                    bool hasConstType = (flags & 1) != 0, hasConstGroup = (flags & 2) != 0, hasConstInstHi = (flags & 4) != 0;
                    uint constType = hasConstType ? br.ReadUInt32() : 0;
                    if (hasConstGroup) br.ReadUInt32();
                    uint constInstHi = hasConstInstHi ? br.ReadUInt32() : 0;
                    for (uint i = 0; i < indexCount; i++)
                    {
                        uint rType = hasConstType ? constType : br.ReadUInt32();
                        if (!hasConstGroup) br.ReadUInt32();
                        uint instHi = hasConstInstHi ? constInstHi : br.ReadUInt32();
                        br.ReadUInt32();
                        uint resOff = br.ReadUInt32();
                        uint fsizeRaw = br.ReadUInt32();
                        br.ReadUInt32();
                        ushort compType = br.ReadUInt16();
                        br.ReadUInt16();
                        if (rType != STBL_TYPE) continue;
                        if ((byte)((instHi >> 24) & 0xFF) != wantLang) continue;
                        int fsize = (int)(fsizeRaw & 0x7FFFFFFF);
                        if (fsize <= 0 || resOff + fsize > fs.Length) continue;
                        long keep = fs.Position;
                        fs.Position = resOff;
                        byte[] raw = br.ReadBytes(fsize);
                        fs.Position = keep;
                        byte[] data = DecompressIfNeeded(raw, compType);
                        if (data != null && data.Length > 21 && data[0] == 'S' && data[1] == 'T' && data[2] == 'B' && data[3] == 'L')
                            return data;
                    }
                }
            }
            catch { }
            return null;
        }

        /// <summary>Index an STBL blob: hash -> byte offset of the length field.</summary>
        public static Dictionary<uint, int> IndexStbl(byte[] data)
        {
            var idx = new Dictionary<uint, int>();
            if (data == null || data.Length < 21) return idx;
            ulong count = BitConverter.ToUInt64(data, 7);
            int pos = 21;
            for (ulong i = 0; i < count; i++)
            {
                if (pos + 7 > data.Length) break;
                uint hash = BitConverter.ToUInt32(data, pos);
                int lenPos = pos + 5;
                ushort slen = BitConverter.ToUInt16(data, lenPos);
                if (lenPos + 2 + slen > data.Length) break;
                if (slen > 0) idx[hash] = lenPos;
                pos = lenPos + 2 + slen;
            }
            return idx;
        }

        public static string ReadIndexed(byte[] data, int lenPos)
        {
            ushort slen = BitConverter.ToUInt16(data, lenPos);
            return Encoding.UTF8.GetString(data, lenPos + 2, slen);
        }

        public static string LangFileCode(byte lang)
        {
            switch (lang)
            {
                case 0x00: return "ENG_US";
                case 0x01: return "CHS_CN";
                case 0x02: return "CHT_CN";
                case 0x03: return "CZE_CZ";
                case 0x04: return "DAN_DK";
                case 0x05: return "DUT_NL";
                case 0x06: return "FIN_FI";
                case 0x07: return "FRE_FR";
                case 0x08: return "GER_DE";
                case 0x0B: return "ITA_IT";
                case 0x0C: return "JPN_JP";
                case 0x0D: return "KOR_KR";
                case 0x0E: return "NOR_NO";
                case 0x0F: return "POL_PL";
                case 0x11: return "POR_BR";
                case 0x12: return "RUS_RU";
                case 0x13: return "SPA_ES";
                case 0x15: return "SWE_SE";
            }
            return null;
        }

        /// <summary>Map a locale code (e.g. "zh_cn", "zh_tw", "en_us", "ja_jp", "ko_kr") to Sims 4 STBL language byte.</summary>
        public static byte LocaleToStblByte(string locale)
        {
            string l = (locale ?? "").Trim().ToLowerInvariant().Replace('-', '_');
            if (l.StartsWith("zh_tw") || l.StartsWith("zh_hk") || l.StartsWith("cht")) return 0x02;
            if (l.StartsWith("zh") || l.StartsWith("chs")) return 0x01;
            if (l.StartsWith("en")) return 0x00;
            if (l.StartsWith("cs")) return 0x03;
            if (l.StartsWith("da")) return 0x04;
            if (l.StartsWith("nl")) return 0x05;
            if (l.StartsWith("fi")) return 0x06;
            if (l.StartsWith("fr")) return 0x07;
            if (l.StartsWith("de")) return 0x08;
            if (l.StartsWith("it")) return 0x0B;
            if (l.StartsWith("ja")) return 0x0C;
            if (l.StartsWith("ko")) return 0x0D;
            if (l.StartsWith("no") || l.StartsWith("nb")) return 0x0E;
            if (l.StartsWith("pl")) return 0x0F;
            if (l.StartsWith("pt")) return 0x11;
            if (l.StartsWith("ru")) return 0x12;
            if (l.StartsWith("es")) return 0x13;
            if (l.StartsWith("sv")) return 0x15;
            return 0xFF;
        }

        /// <summary>Build ordered fallback priority list of STBL language bytes for the current locale.</summary>
        public static List<byte> BuildLangPriority(string gameLocale, string panelLang)
        {
            var list = new List<byte>();
            Action<byte> add = b => { if (b != 0xFF && !list.Contains(b)) list.Add(b); };

            if (!string.IsNullOrEmpty(panelLang) && !string.Equals(panelLang, "auto", StringComparison.OrdinalIgnoreCase))
                add(LocaleToStblByte(panelLang));
            if (!string.IsNullOrEmpty(gameLocale))
                add(LocaleToStblByte(gameLocale));

            // Universal fallbacks: Simplified Chinese (0x01) -> Traditional Chinese (0x02) -> English (0x00)
            add(0x01);
            add(0x02);
            add(0x00);
            return list;
        }

        /// <summary>
        /// Read STBL strings from a single .package file, keeping the highest-priority language per hash.
        /// Also records all hash keys present in the package for universal mod ownership attribution.
        /// </summary>
        public static void ReadPackageStbls(string pkgPath, List<byte> langPriority,
            Dictionary<uint, string> resolvedStrings, Dictionary<uint, int> resolvedRank,
            HashSet<uint> ownedHashes = null)
        {
            try
            {
                using (var fs = new FileStream(pkgPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                using (var br = new BinaryReader(fs))
                {
                    if (fs.Length < 96) return;
                    byte[] magic = br.ReadBytes(4);
                    if (magic[0] != 'D' || magic[1] != 'B' || magic[2] != 'P' || magic[3] != 'F')
                        return;

                    fs.Position = 36;
                    uint indexCount = br.ReadUInt32();
                    uint idxOff32 = br.ReadUInt32();
                    fs.Position = 64;
                    ulong idxOff64 = br.ReadUInt64();
                    long idxOff = idxOff32 != 0 ? (long)idxOff32 : (long)idxOff64;
                    if (idxOff <= 0 || idxOff >= fs.Length || indexCount == 0 || indexCount > 200000)
                        return;

                    fs.Position = idxOff;
                    uint flags = br.ReadUInt32();
                    bool hasConstType = (flags & 1) != 0;
                    bool hasConstGroup = (flags & 2) != 0;
                    bool hasConstInstHi = (flags & 4) != 0;
                    uint constType = hasConstType ? br.ReadUInt32() : 0;
                    uint constGroup = hasConstGroup ? br.ReadUInt32() : 0;
                    uint constInstHi = hasConstInstHi ? br.ReadUInt32() : 0;

                    var stblEntries = new List<Tuple<byte, long, int, ushort>>();
                    for (uint i = 0; i < indexCount; i++)
                    {
                        if (fs.Position + 20 > fs.Length) break;
                        uint rType = hasConstType ? constType : br.ReadUInt32();
                        if (!hasConstGroup) br.ReadUInt32();
                        uint instHi = hasConstInstHi ? constInstHi : br.ReadUInt32();
                        br.ReadUInt32(); // instLo
                        uint resOff = br.ReadUInt32();
                        uint fsizeRaw = br.ReadUInt32();
                        br.ReadUInt32(); // memSize
                        ushort compType = br.ReadUInt16();
                        br.ReadUInt16(); // committed

                        if (rType != STBL_TYPE) continue;
                        int fsize = (int)(fsizeRaw & 0x7FFFFFFF);
                        if (fsize <= 0 || fsize > 16 * 1024 * 1024 || resOff + fsize > fs.Length)
                            continue;
                        byte langByte = (byte)((instHi >> 24) & 0xFF);
                        stblEntries.Add(Tuple.Create(langByte, (long)resOff, fsize, compType));
                    }

                    if (stblEntries.Count == 0) return;

                    // Choose only languages in langPriority (plus first available if none in priority list)
                    bool anyInPriority = false;
                    foreach (var e in stblEntries)
                        if (langPriority.IndexOf(e.Item1) >= 0) { anyInPriority = true; break; }

                    foreach (var e in stblEntries)
                    {
                        byte langByte = e.Item1;
                        int rank = langPriority.IndexOf(langByte);
                        if (rank < 0)
                        {
                            if (anyInPriority) continue;
                            rank = 100 + langByte;
                        }

                        fs.Position = e.Item2;
                        byte[] raw = br.ReadBytes(e.Item3);
                        byte[] data = DecompressIfNeeded(raw, e.Item4);
                        if (data == null || data.Length < 21) continue;
                        ParseStblBytes(data, rank, resolvedStrings, resolvedRank, ownedHashes);
                    }
                }
            }
            catch { }
        }

        private static byte[] DecompressIfNeeded(byte[] raw, ushort compType)
        {
            if (compType == COMP_NONE) return raw;
            if (compType == COMP_REFPACK) return RefPackDecompress(raw);
            if (compType == COMP_ZLIB)
            {
                if (raw.Length <= 2) return null;
                try
                {
                    // Skip 2-byte zlib header (0x78 ...) and inflate raw deflate stream
                    using (var ms = new MemoryStream(raw, 2, raw.Length - 2))
                    using (var ds = new DeflateStream(ms, CompressionMode.Decompress))
                    using (var outMs = new MemoryStream())
                    {
                        ds.CopyTo(outMs);
                        return outMs.ToArray();
                    }
                }
                catch
                {
                    return null;
                }
            }
            return null;
        }

        private static void ParseStblBytes(byte[] data, int rank,
            Dictionary<uint, string> resolvedStrings, Dictionary<uint, int> resolvedRank,
            HashSet<uint> ownedHashes)
        {
            if (data[0] != 'S' || data[1] != 'T' || data[2] != 'B' || data[3] != 'L')
                return;
            ushort ver = BitConverter.ToUInt16(data, 4);
            if (ver < 2 || ver > 6) return;

            ulong count = BitConverter.ToUInt64(data, 7);
            int pos = 21;
            for (ulong i = 0; i < count; i++)
            {
                if (pos + 7 > data.Length) break;
                uint hash = BitConverter.ToUInt32(data, pos);
                pos += 4;
                pos += 1; // flags
                ushort slen = BitConverter.ToUInt16(data, pos);
                pos += 2;
                if (pos + slen > data.Length) break;

                if (ownedHashes != null) ownedHashes.Add(hash);

                int prevRank;
                bool shouldWrite = !resolvedRank.TryGetValue(hash, out prevRank) || rank < prevRank;
                if (shouldWrite && slen > 0)
                {
                    string txt = Encoding.UTF8.GetString(data, pos, slen).Trim();
                    if (!string.IsNullOrEmpty(txt))
                    {
                        resolvedStrings[hash] = txt;
                        resolvedRank[hash] = rank;
                    }
                }
                pos += slen;
            }
        }
    }
}
