// Localized copy for career data files (contracts.json, licences.json, equipment.json).
// Stable keys are entity ids; Traditional Chinese source matches the JSON. UI reads through helpers in
// localize_data.js so game ids stay untranslated. Key scheme: career.copy.<bucket>.<id>.<field>
// (PROTOCOL.md “前端依穩定 key 翻譯”).
import { localize } from '../i18n/index.js';

const STRINGS = localize('career.copy', {
  tetherIncident: {
    tag: "前次斷纜紀錄",
    unknown: "臍帶纜斷裂",
    gland: "機尾纜端斷裂",
    chafe: "臍帶纜磨斷",
    cable: "臍帶纜纜身斷裂",
    distance: "距纜盤 {m} m",
    load: "斷裂時張力 {n} N",
    reputation: "聲譽變動 {delta}",
    pending: "待檢，尚未估價或扣款。"
  },
  cableHandover: {
    readBack: "前班交接單上有停工覆誦。近段有照片，遠段仍未查。",
    noReadBack: "前班交了近段照片，停工覆誦欄空白。遠段沒有查驗紀錄。",
    noLane: "找不到前班近段交件紀錄。先重新辨認西側支承。",
    rock: "九月的地貌照有東側岩面，可用來核對方向。",
    unlogged: "舊照未記拍攝姿態，重新取景。",
    lastPose: "修前近照 · 深度 {depth} m · 航向 {heading}° · 俯仰 {pitch}°",
    resume: "上次喊停前，你朝 {heading}° 拍了近段。從西側重新看。",
    reacquire: "接續段已經放回去了。先認西側支承，慢慢來。"
  },
  clients: {
    yx: {
      label: "YX 海事服務"
    },
    harbor: {
      label: "港務"
    },
    shipping: {
      label: "船東與船管"
    },
    marine_works: {
      label: "海事工程"
    },
    aquaculture: {
      label: "養殖業者"
    }
  },
  jobs: {
    training: "公司內訓",
    checkout: "下水檢查潛",
    familiarization: "開放水域熟悉",
    gvi: "一般目視檢查（GVI）",
    marine_growth: "海生物量測（Level II）",
    fouling: "船殼附著評級",
    search: "搜尋與確認",
    cp: "陰極防蝕量測（CP）",
    ut: "超音波測厚（UT）",
    net: "網衣巡檢",
    recovery: "回收作業",
    escape: "破網逃魚",
    mooring: "繫泊檢查"
  },
  chapters: {
    "shifts": {
      "title": "有薪實練",
      "summary": "替班做一件小事，回收後領薪。每趟約 2–5 分鐘，可重接，不列入考核。"
    },
    "ch3": {
      "title": "第三章 · 平潮窗口",
      "summary": "八月，風場回傳斷續。兩張工單要各自留存原片。"
    },
    "ch4": {
      "title": "第四章 · 紙上的斷點",
      "summary": "九月，礫環海峽。從一張底片追到畫面外的物件。"
    },
    "ch5": {
      "title": "第五章 · 接通以後",
      "summary": "十月，吊班喊停。再次放行時，把修復段帶回岸台。"
    },
    prologue: {
      title: "序章 · 見習之前",
      summary: "青嶼港內淺水區與港外避風水域：走完程序，拿下見習駕駛員執照。"
    },
    ch1: {
      title: "第一章 · 港口與船舶",
      summary: "漁港碼頭、貨輪船殼與港內搜尋。章末交班複查是二級駕駛員考核。"
    },
    ch2: {
      title: "第二章 · 養殖場",
      summary: "青灣箱網：網衣巡檢、死魚回收，與破網逃魚緊急處理。需要二級駕駛員執照。"
    }
  },
  contracts: {
    "shift_pool_trim": {
      "title": "早班 · 定深複檢",
      "clientName": "YX 海事服務 · 維修班",
      "summary": "約 2 分鐘。替維修班試車，練習收推力、穩住五秒。",
      "brief": "昨晚剛調過配重。入水後解鎖，沿目前航向前進，邊看工單距離邊下潛到 4.4 m。在測點穩住五秒，倒回池心，再慢慢上浮。",
      "radio": {
        "speaker": "馬力",
        "start": "早餐還熱。先下水，解鎖。",
        "done": "試車單我簽。你的蛋餅在桌上。",
        "lines": {
          "unlock": {
            "speaker": "馬力",
            "text": "看距離，快到測點就收推力。留點空間煞停。"
          },
          "trim": {
            "speaker": "周楷",
            "text": "五秒到了。往池心退，我收線。"
          }
        }
      },
      "deliverables": {
        "unlock": "入水後解鎖推進器",
        "trim": "前進至測點，在水深 4.4 m 穩住五秒",
        "recover": "退回池心，上浮至 1.6 m 以內"
      }
    },
    "shift_pile_plate": {
      "title": "補拍 · 二號樁牌",
      "clientName": "YX 海事服務 · 港內班",
      "summary": "約 3 分鐘。替交班簿補一張樁牌，練習停在樁外取景。",
      "brief": "上張照片只拍到半個數字。向北靠近正前方的二號樁，在水深 2.8 m 處停下。離樁約 2–3 m，用機載鏡頭拍下號碼，再向南退回投放點。",
      "radio": {
        "speaker": "方晴",
        "start": "正前方，中間那根。我要看整個二。",
        "done": "交班簿補齊了，謝啦。",
        "lines": {
          "approach": {
            "speaker": "周楷",
            "text": "流往樁那邊送。留點距離。"
          },
          "plate": {
            "speaker": "方晴",
            "text": "這張行。往南退，退開再浮。"
          }
        }
      },
      "deliverables": {
        "approach": "朝北靠近二號樁，水深 2.8 m",
        "plate": "機載鏡頭拍二號樁牌",
        "recover": "回投放點，上浮至 1.6 m 以內"
      }
    },
    "shift_chain": {
      "title": "潮間 · 繫船鏈",
      "clientName": "青嶼港 · 碼頭班",
      "summary": "約 4 分鐘。逆著橫流穩住鏡頭，替碼頭班拍下垂最低的一段鏈。",
      "brief": "碼頭班要比對 A1 和 A2 間的鏈條下垂量。沿樁外北上，在鏈西側、水深 2 m 穩住三秒。朝東微微抬頭，拍齊最低一段的兩端。往西南退回艇邊，別從鏈下穿。",
      "radio": {
        "speaker": "林岑",
        "start": "走樁外。纜別搭到鏈上。",
        "done": "把潮位跟照片記在一起。",
        "lines": {
          "steady": {
            "speaker": "周楷",
            "text": "穩了。往東看，鏡頭抬一點。"
          },
          "bend": {
            "speaker": "林岑",
            "text": "兩端都有。往西南退。"
          }
        }
      },
      "deliverables": {
        "steady": "在 A1、A2 之間的外側穩住三秒",
        "bend": "保持站位，拍齊鏈底兩端",
        "recover": "回投放點，上浮至 1.6 m 以內"
      }
    },
    "shift_net_watch": {
      "title": "平潮 · 巡網一段",
      "clientName": "青灣箱網 · 巡網班",
      "summary": "約 5 分鐘。補網班在等破洞近照，順流巡到五點鐘再回來。",
      "brief": "從南側六點鐘下水，前進約 1 m，拍水深 7 m 的上破洞。離網 2–5 m，水深保持 5–9 m，沿網向東巡到五點鐘。魚群過去再靠近，沿原路退回南邊。",
      "radio": {
        "speaker": "周楷",
        "start": "先拍上面那個洞。魚擋著就等一下。",
        "done": "纜收好了。補網班可以接手了。",
        "lines": {
          "tear": {
            "speaker": "方晴",
            "text": "補網班收到了。沿網往東，巡到五點。"
          },
          "arc": {
            "speaker": "周楷",
            "text": "這段夠了。原路回來，線我收。"
          }
        }
      },
      "deliverables": {
        "tear": "拍南面上破洞，水深 7 m",
        "arc": "距網 2–5 m，水深 5–9 m，六點巡到五點",
        "recover": "回投放點，上浮至 1.6 m 以內"
      }
    },
    "c3_window": {
      "title": "平潮的三秒",
      "clientName": "風場維運班",
      "summary": "穩住機身，留下 C 腿陽極原片。",
      "brief": "在 C 腿西南側朝東北，深度 12 m。穩住三秒，拍齊陽極兩端。向南退離鋼架，再向東南回艇。",
      "radio": {
        "speaker": "周楷",
        "start": "東流會送你過去，別急著加推。",
        "done": "原片時間我抄好了。北邊還有一張單。",
        "partial": "沒看清的格子先留白。",
        "lines": {
          "steady": {
            "speaker": "周楷",
            "text": "深度穩了。看著上下兩端，別讓橫流帶走。"
          },
          "anode": {
            "speaker": "方晴",
            "text": "時間記下來了。向南退開，再往東南回艇。"
          },
          "licence": {
            "speaker": "林岑",
            "text": "這張留給明年比對。一級考核通過。"
          }
        }
      },
      "deliverables": {
        "steady": "在 C 腿外穩住三秒",
        "anode": "拍 C 腿陽極",
        "withdraw": "從鋼架南面繞往東南，升至 8 m",
        "return": "回東南側艇邊上浮至 1 m 內"
      }
    },
    "c3_handoff": {
      "title": "兩份班簿",
      "clientName": "風場維運班",
      "summary": "繞過立管取得 B 腿側照，完成資深考核。",
      "brief": "朝南拍立管和托架，從北側橫移向東。在 B 腿北面 12 m 穩住三秒，朝西南拍齊陽極兩端，再回西北側小艇。",
      "radio": {
        "speaker": "林岑",
        "start": "那根是風場立管，別把外海電信單混進來。",
        "done": "兩張分開存。外海那張，明早跟船去。",
        "partial": "交已查區，剩下交給下一班。",
        "lines": {
          "pipe": {
            "speaker": "馬力",
            "text": "托架看清了。從北面走，慢慢往東移。"
          },
          "clear": {
            "speaker": "周楷",
            "text": "向西南看。只拍陽極，別鑽進鋼架。"
          },
          "licence": {
            "speaker": "林岑",
            "text": "資深考核通過。明早那張電信單，你主駕。"
          }
        }
      },
      "deliverables": {
        "pipe": "拍立管與托架",
        "clear": "停在 B 腿外三秒",
        "brace": "拍 B 腿陽極",
        "withdraw": "向西北退出鋼架，升至 8 m",
        "return": "回西北側艇邊上浮至 1 m 內"
      }
    },
    "c4_negative": {
      "title": "兩頁底片",
      "clientName": "海纜修復班",
      "summary": "把斷端與拖痕放進同一張照片，再近拍外皮。",
      "brief": "在斷端 4 m 外確認隔離放行，向北俯拍。把兩個斷端和拖痕同框，再靠近東端外皮。離底留餘裕，水濁就退。",
      "radio": {
        "speaker": "谷弦",
        "start": "風場那頁抽開。今天只看電信纜。",
        "done": "原片收到了。右邊那塊硬殼，請再補一張。",
        "partial": "現有原片照收，缺頁交補班。",
        "lines": {
          "permit": {
            "speaker": "谷弦",
            "text": "兩端都要留在畫面裡，旁邊那道泥脊也要。"
          },
          "frame": {
            "speaker": "谷弦",
            "text": "現在靠近東端。只拍外皮，別攪底。"
          }
        }
      },
      "deliverables": {
        "permit": "確認隔離與放行",
        "frame": "斷端與拖痕同框",
        "end": "東側外皮近照",
        "withdraw": "沿來路升至艇側 12 m 回收區",
        "return": "退回小艇上浮"
      },
      "hazards": {
        "frame": "未確認隔離放行就進入斷端區"
      }
    },
    "c4_perimeter": {
      "title": "框外",
      "clientName": "海纜修復班",
      "summary": "用岩面作參照，記下硬殼的相對位置。",
      "brief": "先拍東側岩面，再保持至少 1.8 m 距離把硬殼拍進去。留在原處，定位跳動時不能填精確船位。",
      "radio": {
        "speaker": "林岑",
        "start": "先找前班拍過的岩面。",
        "done": "用途待查。收纜班另核了海事紀錄，九月這段是錨拖斷的。",
        "partial": "缺少參照，留下原片，不推算船位。",
        "lines": {
          "rock": {
            "speaker": "周楷",
            "text": "船位又跳了。把岩面留在框內，鏡頭移向左邊的硬殼。"
          },
          "case": {
            "speaker": "林岑",
            "text": "位置只記相對岩面。用途待查，東西留在原處。"
          }
        }
      },
      "deliverables": {
        "rock": "拍東側岩面",
        "case": "拍硬殼與岩面",
        "hold": "標記用途待查，原位留置",
        "withdraw": "沿來路升至艇側 12 m 回收區",
        "return": "回艇上浮"
      },
      "hazards": {
        "case": "進入硬殼周圍 1.8 m 留置區"
      }
    },
    "c5_suspend": {
      "title": "吊班暫停",
      "clientName": "修纜船值班桌",
      "summary": "從回收通道外取景，收到停工令就撤回。",
      "brief": "岸台確認民用海纜遇襲。從通道南側向下拍近段，查有無舊網。留在站位等甲板通報，別跨過海纜。",
      "radio": {
        "speaker": "方晴",
        "start": "岸上只剩備援，診所又在抄名單。",
        "done": "吊具停妥。只簽近段，遠段留給下一班。",
        "partial": "我在艇邊接你。",
        "lines": {
          "lane": {
            "speaker": "谷弦",
            "text": "外船逼近，船長下令停工。吊具已停。請覆誦。"
          },
          "stop": {
            "speaker": "方晴",
            "text": "停工時間記好了。艇邊可以回收，沿來路退。"
          }
        }
      },
      "deliverables": {
        "outside": "停在通道外",
        "lane": "回拍近端",
        "stop": "覆誦停工令，標記遠段未查",
        "withdraw": "沿來路升至艇側 12 m 回收區",
        "return": "退出工作區並上浮"
      }
    },
    "c5_callback": {
      "title": "第一通回電",
      "clientName": "海纜修復班",
      "summary": "複查接續前後的支承，記下能見範圍。",
      "brief": "船方重新放行。由西向東拍支承和套管，避開泥霧。岸端測試由值班台另做。",
      "radio": {
        "speaker": "方晴",
        "start": "接續段放回去了。用上次那張地貌照找路。",
        "done": "岸測通了，診所先接。家裡那則留言，晚了三個鐘頭才到。",
        "partial": "能看清的先交。我請馬力帶補班。",
        "lines": {
          "west": {
            "speaker": "谷弦",
            "text": "往東平移，套管兩頭都要拍到。"
          },
          "east": {
            "speaker": "余禾",
            "text": "只簽看得清的地方。線路我從岸上測。"
          }
        }
      },
      "deliverables": {
        "west": "拍西側支承",
        "sleeve": "拍接續套管",
        "east": "拍東側支承",
        "scope": "僅簽可見外觀，泥覆區留白",
        "withdraw": "沿來路升至艇側 12 m 回收區",
        "return": "回小艇上浮"
      }
    },
    p0_induction: {
      title: "新人內訓：港內淺水操作課",
      clientName: "YX 海事服務 · 訓練",
      summary: "馬力陪飛。港內平潮認 2 號樁、蟹籠與浮碼頭卸扣，鬆桿時學定深微調。",
      brief: "青嶼港內避風淺水區，陰天上午、平潮。周楷看纜，馬力帶飛。先在港裡練，不出港。依次帶回樁牌、蟹籠與錨鏈卸扣的照片，由林岑點收。",
      radio: {
        speaker: "林岑",
        start: "向潮－指揮呼叫 R-1。先在港裡練，不出港。",
        done: "收工。程序過了。"
      }
    },
    p1_pool_checkout: {
      title: "水池檢查潛",
      clientName: "YX 海事服務 · 訓練",
      summary: "水池檢查潛：解鎖、懸停、三面池壁各拍一張、回投放點。約 15–20 分。",
      brief: "工單 YX-TR-001。載具 YX Model R。完成預潛檢查表後入水；解鎖推進器，人已經在圈裡，原地懸停 6 秒，再依序拍北、東、南三面池壁，最後回投放點。水面外禁止解鎖。",
      radio: {
        speaker: "林岑",
        start: "入水。人離甲板再解鎖。",
        done: "照片夠了。準備回收。",
        partial: "人機回來就好。重跑本趟。"
      },
      deliverables: {
        unlock: "解鎖推進器",
        hover: "原地懸停 6 秒（人已經在圈裡）",
        photo_north: "北池壁照片",
        photo_east: "東池壁照片",
        photo_south: "南池壁照片",
        depth_hold: "定深功能確認",
        recover: "回投放點，準備回收"
      }
    },
    p2_open_water: {
      title: "開放水域熟悉（見習考核）",
      clientName: "YX 海事服務 · 訓練",
      summary: "見習考核：四個檢查點、定深、鬆桿看漂移。全程真實模式。約 15–20 分。",
      brief: "工單 YX-TR-002。青嶼港外避風水域。依序通過四個檢查點，定深保持，途中鬆桿觀察漂移再穩住，回投放點。微流；推力不等於速度。考核強制真實設定。通過後頒發見習駕駛員執照。",
      radio: {
        speaker: "林岑",
        start: "R-1，四個浮標檢查點。依序。",
        done: "熟悉夠了。回船。",
        partial: "回來對。重跑熟悉趟。"
      },
      deliverables: {
        unlock: "解鎖推進器",
        cp1: "檢查點 1",
        depth_hold: "開啟定深",
        cp2: "檢查點 2",
        drift: "在二號檢查點懸停 3 秒，看漂移",
        cp3: "檢查點 3",
        cp4: "檢查點 4",
        recover: "回投放點上浮"
      }
    },
    c1_pier_level1: {
      title: "碼頭外的第一張工單",
      clientName: "北堤漁港管理處",
      summary: "Level I 巡視：棧橋六根樁各拍一張樁身照，纜線不要繞樁。",
      brief: "管理處要在颱風季前做一次 Level I 巡視，只要覆蓋、不要量測。人已經對著 A1。"
        + "沿 A 列外側往北拍三根，從樁間空隙橫渡到 B 列，再沿 B 列外側往南拍完，在 B 列外上浮。"
        + "不要從樁身中間穿，也不要原路折返，纜線才不會繞樁。碼頭壁面有空就順手拍一張（不會多付錢）。",
      radio: {
        speaker: "林督導",
        start: "第一張外面的單子。阿禾在甲板看線，你專心看樁。",
        done: "管理處說照片很清楚。他們以前收過一整卷只拍到泥巴的。",
        partial: "先交這些。剩下的樁我跟管理處說改天補。"
      },
      deliverables: {
        lane_a1: "外側車道，A1 在前方",
        pile_a1: "A 列 1 號樁",
        mid_a12: "外側到 A2 中途",
        lane_a2: "沿外側到 A2",
        pile_a2: "A 列 2 號樁",
        mid_a23: "外側到 A3 中途",
        lane_a3: "沿外側到 A3",
        pile_a3: "A 列 3 號樁",
        bay_out: "轉進樁間",
        bay_mid: "樁間中段",
        bay_in: "樁間北段",
        gap_b: "B 列外側",
        pile_b3: "B 列 3 號樁",
        lane_b2: "沿外側到 B2",
        pile_b2: "B 列 2 號樁",
        lane_b1: "沿外側到 B1",
        pile_b1: "B 列 1 號樁",
        quay: "碼頭壁面概況（加分）",
        recover: "在 B 列外側上浮"
      }
    },
    c1_pier_level2: {
      title: "碼頭 Level II 抽樣：海生物量測",
      clientName: "北堤漁港管理處",
      summary: "指定三根樁、各兩個高程，用雷射比例尺量海生物厚度。",
      brief: "上次的照片管理處看完，想知道附著到底多厚。人已經在 A3 外側。"
        + "先量這一根的 4 m 和 12 m，再沿外側到 A1 量上下兩點，從樁間橫渡到 B2 量完，在橫渡那一側上浮。"
        + "正對樁面、停穩，讓雷射點落在附著層上。不要穿樁。",
      radio: {
        speaker: "林督導",
        start: "雷射點要落在藤壺上，不是落在魚上。",
        done: "數字很漂亮。管理處說要拿去跟去年比，你可以當作被誇了。",
        partial: "缺的那幾點我記下來，下次潮況好再補。"
      },
      deliverables: {
        a3_upper: "A3 樁 · 水深 4 m",
        a3_lower: "A3 樁 · 水深 12 m",
        lane_a1: "沿外側到 A1",
        a1_lower: "A1 樁 · 水深 12 m",
        a1_upper: "A1 樁 · 水深 4 m",
        bay_south: "轉到樁間",
        bay_half: "樁間中段，下一根樁在前方",
        bay_mid: "樁間橫渡",
        gap_b2: "B2 外側",
        b2_upper: "B2 樁 · 水深 4 m",
        b2_lower: "B2 樁 · 水深 12 m",
        b2_photo: "B2 樁附著層近照（加分）",
        recover: "在橫渡處上浮"
      }
    },
    c1_hull_fouling: {
      title: "貨輪船殼附著評級",
      clientName: "海鷗航運船管部",
      summary: "80 m 貨輪：兩側舭龍骨、螺槳、舵各拍一張評級照。靠近螺槳前先確認 LOTO。",
      brief: "船管部要決定這次靠港要不要順便清船底。人在船尾。先拍右舷舭龍骨，繞過舵的後方到左舷再拍，"
        + "然後回到船尾看螺槳和舵。不要從船底橫穿。螺槳區先跟船上確認主機停機、軸系上鎖（LOTO），"
        + "沒確認之前離螺槳三公尺以內就算安全違規。",
      radio: {
        speaker: "阿禾",
        start: "輪機長說主機停了，但你還是要聽到他親口說上鎖。",
        done: "船管說評級夠清楚，他們決定下週再清，算你幫公司省錢。",
        partial: "有拍到的先給船管，螺槳那邊下次再來。"
      },
      deliverables: {
        keel_starboard: "右舷舭龍骨",
        stern_gate: "船尾右舷，準備換到左舷",
        port_gate: "船尾左舷",
        keel_port: "左舷舭龍骨",
        stern_return: "回到船尾左側",
        prop_gate: "船尾正後方",
        loto: "主機停機、軸系上鎖（LOTO）",
        propeller: "螺槳葉片",
        rudder: "舵",
        recover: "回船尾上浮"
      }
    },
    c1_dropped_object: {
      title: "港內掉落物",
      clientName: "北堤疏濬工程隊",
      summary: "能見度不到一公尺：先用聲納找到掉落的測量儀，再貼近用相機確認。",
      brief: "工程隊的測量儀從工作船上掉下去了。人已經在回波前方約八公尺，同一條線上。水很濁，相機看不到一公尺。坐底用成像聲納掃，讀方位，沿這條線慢慢接近，貼近到能看清楚再拍照確認。不要用推進器把泥打起來。",
      radio: {
        speaker: "工程隊 老蔡",
        start: "那台儀器比我的車還貴，拜託了。",
        done: "找到了！潛水員下午去掛繩。我欠你一個便當。",
        partial: "至少知道大概在哪了，謝啦。"
      },
      deliverables: {
        contact: "以聲納找到回波並接近",
        confirm_photo: "相機確認：測量儀",
        recover: "在回波旁上浮"
      }
    },
    c1_quay_cp: {
      title: "碼頭鋼板樁防蝕抽測",
      clientName: "北堤漁港管理處",
      summary: "支線：碼頭壁三個點用 CP 探針頂住讀電位，找出保護不足的地方。",
      brief: "管理處追加一張小單：人已經在碼頭壁南端，沿壁面往北量三個點的陰極防蝕電位，在北端上浮。探針輕輕頂住壁面附近、停穩才有讀數；撞上去讀數不算。讀數比 −800 mV 正的地方就是保護不足。",
      radio: {
        speaker: "林督導",
        start: "這次是要你碰它，但要溫柔地碰。",
        done: "第三點保護不足，管理處會安排換陽極。很好的發現。",
        partial: "先交這兩點。"
      },
      deliverables: {
        cp_west: "碼頭壁 南段 · 水深 6 m",
        cp_mid: "碼頭壁 中段 · 水深 8 m",
        cp_east: "碼頭壁 北段 · 水深 6 m",
        recover: "在北端上浮"
      }
    },
    c1_hull_ut: {
      title: "船殼測厚抽點",
      clientName: "海鷗航運船管部",
      summary: "支線：船殼舷側四個點用超音波測厚，船級年檢要用。",
      brief: "船管部的船級年檢需要舷側抽點測厚。人在右舷。先量右舷前後兩點，再從船尾外側繞到左舷量完，在左舷上浮。不要從船底橫穿。探頭貼住鋼板、停穩，讀數才可信。",
      radio: {
        speaker: "阿禾",
        start: "四個點，量完就收工。今天甲板便當是排骨。",
        done: "都在容許範圍內。驗船師會很開心，船東會更開心。",
        partial: "缺的點驗船師會再要，先交。"
      },
      deliverables: {
        ut_sb_fwd: "右舷 船中前",
        ut_sb_aft: "右舷 船中後",
        stern_aft: "右舷船尾",
        stern_quarter: "船尾外側",
        stern_port: "繞過船尾",
        stern_clear: "左舷船尾",
        ut_ps_aft: "左舷 船中後",
        ut_ps_fwd: "左舷 船中前",
        recover: "在左舷上浮"
      }
    },
    c1_signoff_exam: {
      title: "章末：交班前複查（二級考核）",
      clientName: "北堤漁港管理處",
      summary: "二級考核：回到上次的三個異常點，照原本的角度重拍，讓下一班找得到。全程真實模式。",
      brief: "這是二級駕駛員考核，也是一張真的工單：管理處要比對上次的三個異常有沒有惡化。人在 A2 外側。"
        + "先拍水深 10 m 的裂痕，沿外側橫渡到 B3 拍剝落，再沿碼頭壁做定點目視和南段缺角，在壁端上浮。"
        + "不要穿樁，也不要原路折返。",
      radio: {
        speaker: "林督導",
        start: "考官還是我。照片要讓下一班的人看得懂，這就是考題。",
        done: "通過。二級證會寄到公司，下個月開始你可以接養殖場的案子了。",
        partial: "差一點。照片角度再練練，下週再考。"
      },
      deliverables: {
        a2_crack: "A2 樁 · 水深 10 m 裂痕",
        lane_north: "沿外側往北",
        cross_bay: "從樁間橫渡",
        gap_b: "B 列外側",
        b3_spall: "B3 樁 · 水深 12 m 剝落",
        quay_station: "碼頭壁中段 · 定點目視",
        quay_chip: "碼頭壁南段 · 水深 10 m 缺角",
        recover: "在壁端上浮"
      }
    },
    c2_net_inspection: {
      title: "網衣巡檢",
      clientName: "青灣箱網／翁慈",
      summary: "工單 YX-AQ-001：找出兩處破洞拍照，以時鐘方位與深度回報，再沿網外側巡下游半圈。燈勿過亮。",
      brief: "客戶：青灣箱網／翁慈。地點：折帆灣箱網 3 號圈。載具：YX Model R（燈調暗）。"
        + "人已經在破洞這一側：先拍兩個洞並回報時鐘方位與深度，再從南側往東，沿網外側巡下游半圈到北側（覆蓋率計分），原路回到同一側回收。"
        + "纜盤在南側、流往東，上流面（西側）的纜會被流壓上網，這趟不巡，留白註明。"
        + "海況：流 0.3–0.8 kn；能見度中等；魚群密集。"
        + "注意：東側下流面的網衣被流吹鼓，繞過去前先讓出距離；推進器勿吸網；燈勿過亮嚇魚。",
      radio: {
        speaker: "翁慈",
        start: "網台－翁。三號圈，例行網衣。燈別太亮，魚會瘋。",
        done: "座標收到。安排補網。",
        partial: "先補找到的洞，剩下改期再查。"
      },
      deliverables: {
        hole_upper: "破洞 · 水深約 7 m",
        hole_upper_report: "回報上破洞方位與深度",
        hole_lower: "破洞 · 水深約 13 m",
        hole_lower_report: "回報下破洞方位與深度",
        lap: "沿網外側巡下游半圈（南→東→北，約 4–14 m）",
        recover: "回投放點回收"
      }
    },
    c2_mort_recovery: {
      title: "死魚回收",
      clientName: "青灣箱網／翁慈",
      summary: "工單 YX-AQ-002：從走道放 Model V 進網內，夾取死魚放入收集籃。",
      brief: "客戶：青灣箱網。地點：三號圈網底。載具：YX Model V＋夾爪；收集籃在網底交接點。"
        + "工作內容：夾取指定死魚放入收集籃（至少三尾）。海況同場；網底易揚沙。"
        + "注意：掉落可重夾；碰網過多扣分。"
        + "派 Model V：輕作業型已有機械臂，不必在觀測型 R 上另掛輕夾爪。",
      radio: {
        speaker: "翁慈",
        start: "底層有死魚。夾上來。",
        done: "數量夠。謝謝。",
        partial: "先收這些，剩下場方自行。"
      },
      deliverables: {
        lift_fish: "夾起死魚並提離網底（至少三尾）",
        basket_fish: "放入網底收集籃（至少三尾）",
        extra_fish: "再多收一尾（加分）",
        recover: "回到網內下水點回收"
      }
    },
    c2_escape_event: {
      title: "大事件：破網逃魚",
      clientName: "青灣箱網／翁慈",
      summary: "工單 YX-AQ-009（緊急）：密度異常下降。先找優先破洞拍照回報，確認周邊裂縫，監看至場方到位。",
      brief: "客戶：青灣箱網／翁慈。監測發現三號圈密度異常下降。"
        + "緊急順序：1) 找到主要破洞並拍照定位（方位／深度）；2) 沿破洞周邊確認是否擴大或多處；3) 回報場方補網隊，ROV 監看至場方確認或安全中止。"
        + "流轉強；魚群躁動。先定位再情緒；勿高速追魚；人機與網衣安全優先。窗口約十二分鐘級。",
      radio: {
        speaker: "翁慈",
        start: "密度掉了！快！燈別太亮！",
        done: "補網到位。你們可收。",
        partial: "座標已交。先堵住再說情緒。"
      },
      deliverables: {
        priority_hole: "優先破洞拍照定位",
        priority_report: "回報主破洞方位與深度",
        secondary_hole: "周邊小裂確認拍照",
        watch: "破洞前監看至場方確認（約 20 秒）",
        recover: "回投放點回收"
      }
    },
    c2_mooring_exam: {
      title: "支線：颱風過後的錨繩",
      clientName: "東澳外海箱網場",
      summary: "沿南側兩條錨繩從浮標看到錨，記錄錨繩狀況。",
      brief: "颱風剛過，場長要確認繫泊還撐得住。人在東南浮標：沿這一條錨繩看到錨，再經南側導標換到西南錨繩，不要橫穿網箱。自己的纜線不要跨過錨繩。",
      radio: {
        speaker: "林督導",
        start: "湧浪會讓你上下晃，那是正常的，不是你的錯。",
        done: "兩條錨繩都記下了。場方照你的照片排檢修。",
        partial: "還差一段，等下一個平潮再補看。"
      },
      deliverables: {
        east_buoy: "東南角浮標下方",
        east_line: "東南錨繩中段",
        east_anchor: "東南錨",
        south_near: "南側導標，離開錨繩",
        south_mid: "南側中段導標",
        south_far: "西南導標",
        south_west: "西南錨繩外側",
        west_anchor: "西南錨",
        west_line: "西南錨繩中段",
        west_buoy: "西南角浮標下方",
        recover: "在西南浮標上浮，工作船過來接"
      }
    }
  },
  grades: {
    none: {
      label: "學員（未持照）",
      short: "學員",
      opens: "公司內訓與水池檢查潛"
    },
    trainee: {
      label: "見習駕駛員",
      short: "見習",
      opens: "港內簡單檢查：碼頭 Level I、船殼、港內搜尋"
    },
    grade2: {
      label: "二級駕駛員",
      short: "二級",
      opens: "碼頭與船殼細部檢查、養殖場"
    },
    grade1: {
      label: "一級駕駛員",
      short: "一級",
      opens: "離岸風場 B 腿檢查與資深考核"
    },
    senior: {
      label: "資深駕駛員",
      short: "資深",
      opens: "海纜斷端勘查、通道確認與接續後複查"
    },
    supervisor: {
      label: "主管",
      short: "主管",
      opens: "作業級任務的監看與指揮（後續章節）"
    }
  },
  endorsements: {
    aquaculture: {
      label: "箱網作業簽注"
    }
  },
  items: {
    laser_scaler: {
      label: "雷射比例尺",
      use: "兩道平行雷射點打在目標上，影像裡就有已知間距，可以量尺寸。",
      unlocks: "海生物厚度、缺陷尺寸等量測交付（Level II 工單）"
    },
    imaging_sonar: {
      label: "成像聲納",
      use: "能見度不足時以聲波成像找目標與結構，再用相機確認。",
      unlocks: "港內掉落物等搜尋工單"
    },
    cp_probe: {
      label: "陰極防蝕（CP）探針",
      use: "探針頂住鋼構，讀取對參考電極的電位，判斷防蝕是否足夠。",
      unlocks: "鋼板樁、鋼構的 CP 量測交付"
    },
    ut_gauge: {
      label: "超音波測厚儀（UT）",
      use: "探頭貼住鋼板量剩餘壁厚，找出腐蝕減薄處。",
      unlocks: "船殼與鋼構的測厚交付"
    },
    gripper: {
      label: "作業夾爪套件",
      use: "YX Model V 機械臂的作業夾爪與收集籃，回收類工單的標準配備。",
      unlocks: "死魚、掉落物等回收工單"
    },
    sticker_yx_logo: {
      label: "YX 公司標誌貼紙",
      use: "機身兩側的 YX 標誌。客戶在甲板上一眼就知道是誰家的機子。"
    },
    sticker_yx_stripe: {
      label: "YX 橘白塗裝條紋",
      use: "公司船隊的橘白斜紋，在混水裡比較好找。"
    }
  }
});

export const COPY = STRINGS;
