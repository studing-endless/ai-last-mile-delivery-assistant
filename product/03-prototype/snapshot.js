window.REVIEW_SNAPSHOT = {
  "cases": [
    {
      "id": "N",
      "title": "作业时间缩短",
      "version": "N · 1",
      "source": "已保存规划 [运行 L] · 原站序回放",
      "route_id": "RouteID_00143bdd-0a6b-49ec-bb35-36593d303e77",
      "date": "2018-07-27",
      "stops": 119,
      "packages": 276,
      "historical": {
        "driving_seconds": 9618.8,
        "planned_service_time_seconds_sum": 12940.9,
        "waiting_seconds": 0.0,
        "total_operation_seconds": 22559.7,
        "risk_package_count": 0,
        "risk_stop_count": 0
      },
      "suggested": {
        "driving_seconds": 8423.0,
        "planned_service_time_seconds_sum": 12940.9,
        "waiting_seconds": 0.0,
        "total_operation_seconds": 21363.9,
        "risk_package_count": 0,
        "risk_stop_count": 0
      },
      "returns": {
        "historical": "2018-07-27T22:18:09.700000+00:00",
        "suggested": "2018-07-27T21:58:13.900000+00:00"
      },
      "new_risk": 0,
      "new_risk_stops": 0,
      "risk": [],
      "waiting": [],
      "history_review": null,
      "valid": {
        "historical": true,
        "suggested": true
      },
      "block_reason": null
    },
    {
      "id": "B",
      "title": "少开车，反而晚结束",
      "version": "B · 1",
      "source": "D1 案例 B / 已保存规划 · 原站序回放",
      "route_id": "RouteID_00143bdd-0a6b-49ec-bb35-36593d303e77",
      "date": "2018-07-27",
      "stops": 119,
      "packages": 276,
      "historical": {
        "driving_seconds": 9618.8,
        "planned_service_time_seconds_sum": 12940.9,
        "waiting_seconds": 0.0,
        "total_operation_seconds": 22559.7,
        "risk_package_count": 0,
        "risk_stop_count": 0
      },
      "suggested": {
        "driving_seconds": 8495.8,
        "planned_service_time_seconds_sum": 12940.9,
        "waiting_seconds": 1347.7,
        "total_operation_seconds": 22784.4,
        "risk_package_count": 0,
        "risk_stop_count": 0
      },
      "returns": {
        "historical": "2018-07-27T22:18:09.700000+00:00",
        "suggested": "2018-07-27T22:21:54.400000+00:00"
      },
      "new_risk": 0,
      "new_risk_stops": 0,
      "risk": [],
      "waiting": [
        {
          "stop": "BP",
          "historical": 0.0,
          "suggested": 1347.7,
          "arrival": "2018-07-27T17:07:32.300000+00:00",
          "service": "2018-07-27T17:30:00+00:00"
        }
      ],
      "history_review": "REJECTED",
      "valid": {
        "historical": true,
        "suggested": true
      },
      "block_reason": null
    },
    {
      "id": "R",
      "title": "新增时间窗口风险",
      "version": "R · 1",
      "source": "固定样本第 7 条 · 将最早截止的投递站移至最后后回放 · 原型情景",
      "route_id": "RouteID_cb40e93e-ba72-4b59-b5bb-d1c2456b6de5",
      "date": "2018-08-02",
      "stops": 74,
      "packages": 191,
      "historical": {
        "driving_seconds": 8649.6,
        "planned_service_time_seconds_sum": 19726.0,
        "waiting_seconds": 0.0,
        "total_operation_seconds": 28375.6,
        "risk_package_count": 0,
        "risk_stop_count": 0
      },
      "suggested": {
        "driving_seconds": 8742.9,
        "planned_service_time_seconds_sum": 19726.0,
        "waiting_seconds": 0.0,
        "total_operation_seconds": 28468.9,
        "risk_package_count": 4,
        "risk_stop_count": 1
      },
      "returns": {
        "historical": "2018-08-03T00:01:59.600000+00:00",
        "suggested": "2018-08-03T00:03:32.900000+00:00"
      },
      "new_risk": 4,
      "new_risk_stops": 1,
      "risk": [
        {
          "stop": "站点 20",
          "package": "包裹 01",
          "reason": "after_window",
          "window": [
            "2018-08-02T16:00:00+00:00",
            "2018-08-02T20:00:00+00:00"
          ],
          "historical_service": "2018-08-02T18:24:36.900000+00:00",
          "service": "2018-08-02T23:10:19.600000+00:00"
        },
        {
          "stop": "站点 20",
          "package": "包裹 02",
          "reason": "after_window",
          "window": [
            "2018-08-02T16:00:00+00:00",
            "2018-08-02T20:00:00+00:00"
          ],
          "historical_service": "2018-08-02T18:24:36.900000+00:00",
          "service": "2018-08-02T23:10:19.600000+00:00"
        },
        {
          "stop": "站点 20",
          "package": "包裹 03",
          "reason": "after_window",
          "window": [
            "2018-08-02T16:00:00+00:00",
            "2018-08-02T23:00:00+00:00"
          ],
          "historical_service": "2018-08-02T18:24:36.900000+00:00",
          "service": "2018-08-02T23:10:19.600000+00:00"
        },
        {
          "stop": "站点 20",
          "package": "包裹 04",
          "reason": "after_window",
          "window": [
            "2018-08-02T16:00:00+00:00",
            "2018-08-02T20:00:00+00:00"
          ],
          "historical_service": "2018-08-02T18:24:36.900000+00:00",
          "service": "2018-08-02T23:10:19.600000+00:00"
        }
      ],
      "waiting": [],
      "history_review": null,
      "valid": {
        "historical": true,
        "suggested": true
      },
      "block_reason": null
    },
    {
      "id": "C",
      "title": "有风险汇总，缺少可核对明细",
      "version": "C · 1",
      "source": "D1 案例 C / M6-4 固定样本第 3 条 · 历史汇总",
      "route_id": "RouteID_fbc6e4e2-5cb2-4367-a24d-833b76698f0f",
      "date": "2018-08-13",
      "stops": 159,
      "packages": 266,
      "historical": {
        "driving_seconds": 13852.2,
        "planned_service_time_seconds_sum": 17668.8,
        "waiting_seconds": 0.0,
        "total_operation_seconds": 31521.0,
        "risk_package_count": 0,
        "risk_stop_count": 0
      },
      "suggested": {
        "driving_seconds": 11825.4,
        "planned_service_time_seconds_sum": 17668.8,
        "waiting_seconds": 0.0,
        "total_operation_seconds": 29494.2,
        "risk_package_count": 2,
        "risk_stop_count": 1
      },
      "returns": null,
      "new_risk": 2,
      "new_risk_stops": 1,
      "risk": null,
      "waiting": null,
      "history_review": null,
      "valid": {
        "historical": false,
        "suggested": false
      },
      "block_reason": "本次原型快照只含汇总，缺少可供复核的当次站序、风险对象和逐站时程。"
    }
  ],
  "historical_ai": {
    "question": "沿用刚才的运行编号。现在单独看等待时间，建议路线比历史路线多等了多少秒？",
    "model_answer": "运行编号 [运行 B] 中，建议路线比历史路线多等待了 5.3 秒。",
    "application_check": "模型未在本轮查询。应用按同一运行补查等待字段，并用查证结果替换错误数值。",
    "displayed_answer": "运行 [运行 B] 的离线模拟估计：\n- 等待时间差值（建议减历史）：1347.7 秒"
  }
};
